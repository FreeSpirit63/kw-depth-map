# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from dataclasses import dataclass, replace
from datetime import datetime
import json
from pathlib import Path
from secrets import token_hex
import os
import sqlite3
from queue import Empty, Queue
from tempfile import TemporaryDirectory, mkdtemp
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageOps
import numpy as np

from artwork import (
    AI_STYLES, LOCAL_STYLES, MONO_STYLES, OPENAI_MODELS, POSE_PRESETS, SIZES, TRACE_DETAIL, TRACE_STYLES,
    black_background, cloud_art, compose_frame, local_art, save_art, styled_prompt, trace_art, variation_prompt,
)
from artwork_border import ArtFrame, BORDER_COLORS, BORDER_PLACEMENTS, BORDER_SHAPES, BORDER_STYLES, cut_svg
from art_frame_editor import ArtFrameEditor
from art_frame_project import load_frame_project, save_frame_project
from artwork_keys import KEY_NAMES, forget_key, key_status, save_key
from depth_output import APP_NAME, atomic_output
from color_picker import ColorPicker, color_value
from image_preview import PreviewPair
from image_costs import ImageCost, SpendingLedger, dollars, image_cost
from image_models import GEMINI_MODELS, model_tip, output_estimate
from local_composition import MANDALA, Motif, PLACEMENTS, compose_motif, prepare_motif
from window_view import fullscreen_button, theme_selector


STYLES = {
    "Free · Local artwork": LOCAL_STYLES,
    "Free · Trace images": tuple(TRACE_STYLES),
}
LOCAL, TRACE = STYLES
CLOUD = {f"{provider} · Text to image": provider for provider in KEY_NAMES}
STYLES.update({mode: tuple(AI_STYLES) for mode in CLOUD})
BATCH_LIMIT = 12
MULTIPLE = "Choose several…"
PROMPT_FOLDER = Path.home() / "Documents" / "KW-DepthmapStudio" / "Prompts"
CREATED_FOLDER = PROMPT_FOLDER.parent / "Created Images"
ORIGINALS_FOLDER = PROMPT_FOLDER.parent / "Original AI Images"
FOREGROUND_MODEL = Path(__file__).resolve().parent / "model" / "isnet-general-use.onnx"


@dataclass(frozen=True)
class Artwork:
    label: str
    source: Image.Image
    preview: Image.Image
    image: Image.Image
    svg: str | None
    warning: str = ""
    frame: ArtFrame | None = None
    unframed: "Artwork | None" = None
    saved_path: Path | None = None
    composition: "Composition | None" = None


@dataclass(frozen=True)
class Composition:
    base: Artwork
    motif: Motif
    detail: str

    def render(self, prepared):
        image, preview, svg = compose_motif(self.base.image, self.base.svg, prepared)
        return replace(self.base, source=image, image=image, preview=preview, svg=svg,
                       label=f"{self.base.label} · {self.motif.name} · {self.motif.placement}", composition=self)


def framed_artwork(art, frame):
    base = art.unframed or art
    if frame.shape == "None":
        return base
    geometry = frame.geometry(base.image.size)
    image, svg = compose_frame(base.image, base.svg, frame, geometry)
    preview = image if base.preview is base.image else compose_frame(base.preview, None, frame, geometry)[0]
    return replace(base, image=image, svg=svg, preview=preview, frame=frame, unframed=base, saved_path=None)


def write_artwork_project(path, art):
    base = art.unframed or art
    save_frame_project(path, art.label, art.frame or ArtFrame(shape="None"),
                       base.image, base.preview, base.svg, base.composition)


def save_named_artwork(path, art):
    """Write the new export and editable project together without overwriting a revision."""
    targets = [path, path.with_suffix(".kwframe")]
    if art.svg is not None:
        targets.insert(1, path.with_suffix(".svg"))
    for target in targets:
        if target.exists():
            raise FileExistsError(tr("Choose a new name. A file with this name already exists.") + "\n" + str(target))
    with TemporaryDirectory(prefix="kw-save-", dir=path.parent) as directory:
        staged = [Path(directory) / target.name for target in targets]
        for file in staged:
            if file.suffix == ".kwframe":
                write_artwork_project(file, art)
            else:
                save_art(file, art.image, art.svg)
        committed = []
        try:
            for file, target in zip(staged, targets):
                # The Windows rename operation fails if the destination already exists.
                file.rename(target)
                committed.append(target)
        except OSError:
            for target in committed:
                target.unlink(missing_ok=True)
            raise


class ArtworkWindow:
    def __init__(self, parent, background, folder, source=None, source_alpha=None, send_to_depth=None):
        self.window = tk.Toplevel(parent)
        self.window.title(f"{APP_NAME} · " + tr("Artwork Studio"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        main = ttk.Frame(self.window, padding=12)
        main.grid(sticky="nsew")
        main.columnconfigure((0, 1), weight=1, uniform="preview")
        main.rowconfigure(3, weight=1)
        self.folder, self.source = Path(folder), source
        self.source_alpha = source_alpha
        self.send_to_depth = send_to_depth
        self.detector = None
        self.batch_folder = None
        self.sources = ()
        self.gallery = []
        self.unsaved = set()
        self.current = 0
        self.selected_styles = ()
        self.results = Queue()
        self.stop = Event()
        self.busy = False
        self.last_cost = None
        self.history_window = None
        try:
            self.spending = SpendingLedger()
        except (OSError, sqlite3.Error):
            self.spending = None
        self.cost_summary = tk.StringVar()
        menu = tk.Menu(self.window)
        self.border_menu = tk.Menu(menu, tearoff=False)
        self.border_menu.add_command(label=tr("Edit selected border…"), command=self.edit_border)
        self.border_menu.add_command(label=tr("Save editable border project…"), command=self.save_editable)
        self.border_menu.add_command(label=tr("Open border project…"), command=self.open_editable)
        menu.add_cascade(label=tr("Borders"), menu=self.border_menu)
        costs_menu = tk.Menu(menu, tearoff=False)
        costs_menu.add_command(label=tr("Image spending history…"), command=self.show_costs)
        menu.add_cascade(label=tr("Costs"), menu=costs_menu)
        self.window.configure(menu=menu)
        self.mode = tk.StringVar(value=LOCAL)
        self.style = tk.StringVar()
        self.size = tk.StringVar(value=next(iter(SIZES)))
        self.openai_model = tk.StringVar(value=OPENAI_MODELS[0])
        self.openai_quality = tk.StringVar(value="High")
        self.gemini_model = tk.StringVar(value=next(iter(GEMINI_MODELS)))
        self.gemini_resolution = tk.StringVar(value="1K")
        self.model_hint = tk.StringVar()
        self.trace_detail = tk.StringVar(value="High")
        self.key = tk.StringVar()
        self.key_label = tk.StringVar()
        self.credential_status = tk.StringVar()
        self.active_provider = None
        self.session_keys = {}
        self.seed = tk.StringVar()
        self.local_image = None
        self.motif_adjustments = {}
        self.local_name = tk.StringVar(value="No design loaded")
        self.motif_placement = tk.StringVar(value=PLACEMENTS[0])
        self.motif_scale = tk.StringVar(value="45")
        self.motif_angle = tk.StringVar(value="0")
        self.motif_repeats = tk.StringVar(value="8")
        self.count = tk.StringVar(value="1")
        self.remove_background = tk.BooleanVar(value=True)
        self.background_choices = {TRACE: False}
        self.last_creator = LOCAL
        self.border_shape = tk.StringVar(value=BORDER_SHAPES[0])
        self.border_style = tk.StringVar(value=BORDER_STYLES[0])
        self.border_placement = tk.StringVar(value=BORDER_PLACEMENTS[0])
        self.border_width = tk.StringVar(value="24")
        self.border_color = tk.StringVar(value="White")
        self.pose_category = tk.StringVar(value=next(iter(POSE_PRESETS)))
        self.pose = tk.StringVar()
        self.status = tk.StringVar()
        self.gallery_label = tk.StringVar(value="No artwork yet")

        controls = ttk.Frame(main)
        controls.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.mode_box = self.choice(controls, "Creator", self.mode, tuple(STYLES), 30)
        self.mode_box.bind("<<ComboboxSelected>>", self.change_mode)
        self.style_box = self.choice(controls, "Style", self.style, LOCAL_STYLES, 18)
        self.style_box.bind("<<ComboboxSelected>>", self.pick_styles)
        self.size_box = self.choice(controls, "Output size", self.size, tuple(SIZES), 28)
        self.detail_box = self.choice(controls, "SVG detail", self.trace_detail, tuple(TRACE_DETAIL), 7)

        options = ttk.Frame(main, padding=(0, 6))
        options.grid(row=1, column=0, columnspan=2, sticky="ew")
        options.columnconfigure(0, weight=1)
        self.local_options = ttk.Frame(options)
        ttk.Label(self.local_options, text=tr("Pattern seed (optional)")).grid(row=0, column=0, padx=(0, 6))
        self.seed_box = ttk.Entry(self.local_options, textvariable=self.seed, width=30)
        self.seed_box.grid(row=0, column=1)
        ttk.Label(self.local_options, text="Leave blank for a new variation each time.").grid(row=0, column=2, padx=7)
        ttk.Label(self.local_options, text="Pick a pattern or Blank canvas, optionally add your own design, "
                  "then click Create artwork below the previews.").grid(row=1, column=0, columnspan=3, sticky="w")
        imports = ttk.Frame(self.local_options)
        imports.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.import_design_button = ttk.Button(imports, text=tr("Add your design…"), command=self.import_local_design)
        self.import_design_button.pack(side="left", padx=(0, 5))
        self.current_design_button = ttk.Button(imports, text=tr("Use current photo"), command=self.use_local_photo)
        self.current_design_button.pack(side="left", padx=(0, 5))
        self.clear_design_button = ttk.Button(imports, text=tr("Clear design"), command=lambda: self.set_local_design(None))
        self.clear_design_button.pack(side="left", padx=(0, 5))
        self.adjust_design_button = ttk.Button(imports, text=tr("Adjust design…"), command=self.adjust_design)
        self.adjust_design_button.pack(side="left", padx=(0, 5))
        self.mandala_button = ttk.Button(imports, text=tr("Mandala from image…"),
                                        command=lambda: self.adjust_design(placement=MANDALA))
        self.mandala_button.pack(side="left", padx=(0, 5))
        ttk.Label(imports, textvariable=self.local_name, width=37).pack(side="left")
        templates = ttk.Frame(self.local_options)
        templates.grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.placement_box = self.choice(templates, "Place design", self.motif_placement, PLACEMENTS, 15)
        self.placement_box.bind("<<ComboboxSelected>>", lambda _event: self.update_motif_controls())
        self.motif_fields = []
        for label, variable, low, high in (("Size (%)", self.motif_scale, 5, 100),
                                           ("Rotate (°)", self.motif_angle, -180, 180),
                                           ("Ring copies", self.motif_repeats, 2, 16)):
            ttk.Label(templates, text=tr(label)).pack(side="left", padx=(0, 4))
            spin = ttk.Spinbox(templates, textvariable=variable, from_=low, to=high, width=5)
            spin.pack(side="left", padx=(0, 8))
            self.motif_fields.append(spin)
        self.trace_options = ttk.Frame(options)
        self.import_button = ttk.Button(self.trace_options, text=tr("Import images…"), command=self.import_image)
        self.import_button.pack(side="left")
        self.source_label = ttk.Label(self.trace_options, text="Current photo loaded" if source else "No image selected")
        self.source_label.pack(side="left", padx=7)
        self.api_options = ttk.Frame(options)
        self.api_options.columnconfigure(1, weight=1)
        ttk.Label(self.api_options, textvariable=self.key_label).grid(row=0, column=0, sticky="w")
        self.key_box = ttk.Entry(self.api_options, textvariable=self.key, show="*")
        self.key_box.grid(row=0, column=1, sticky="ew", padx=8)
        credentials = ttk.Frame(self.api_options)
        credentials.grid(row=0, column=2, sticky="e")
        self.store_button = ttk.Button(credentials, text=tr("Save key"), command=self.store_key)
        self.store_button.pack(side="left")
        self.forget_button = ttk.Button(credentials, text=tr("Forget key"), command=self.remove_key)
        self.forget_button.pack(side="left", padx=(4, 0))
        ttk.Label(self.api_options, text=tr("Describe the image")).grid(row=1, column=0, sticky="nw", pady=(5, 0))
        self.prompt = tk.Text(self.api_options, width=40, height=3, wrap="word",
                              background=background, foreground=self.prompt_color(background))
        self.prompt.configure(insertbackground=self.prompt.cget("foreground"))
        self.prompt.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=(5, 0))
        ttk.Label(self.api_options, text=tr("Poses & themes")).grid(row=2, column=0, sticky="w", pady=(5, 0))
        pose_controls = ttk.Frame(self.api_options)
        pose_controls.grid(row=2, column=1, columnspan=2, sticky="ew", padx=8, pady=(5, 0))
        self.pose_category_box = ttk.Combobox(
            pose_controls, textvariable=self.pose_category, values=tuple(POSE_PRESETS), width=19,
            state="readonly",
        )
        self.pose_category_box.pack(side="left", padx=(0, 5))
        self.pose_category_box.bind("<<ComboboxSelected>>", self.change_pose_category)
        self.pose_box = ttk.Combobox(pose_controls, textvariable=self.pose, width=25, height=15,
                                     state="readonly")
        self.pose_box.pack(side="left", padx=(0, 5))
        self.pose_add = ttk.Button(pose_controls, text=tr("Add pose"), command=self.add_pose)
        self.pose_add.pack(side="left")
        self.change_pose_category()
        ttk.Label(self.api_options, text=tr("Poses / variations")).grid(row=3, column=0, sticky="nw", pady=(5, 0))
        self.variations = tk.Text(self.api_options, width=40, height=3, wrap="word",
                                   background=background, foreground=self.prompt.cget("foreground"),
                                   insertbackground=self.prompt.cget("foreground"))
        self.variations.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=(5, 0))
        ttk.Label(self.api_options, text="Add or edit several poses here. Each line creates a variation.").grid(
            row=4, column=1, columnspan=2, sticky="w", padx=8
        )
        ttk.Label(self.api_options, textvariable=self.credential_status).grid(
            row=5, column=1, sticky="w", padx=8
        )
        ttk.Button(self.api_options, text=tr("Open prompts folder"), command=self.open_prompts).grid(
            row=5, column=2, sticky="e", pady=(4, 0)
        )
        self.openai_options = ttk.Frame(self.api_options)
        self.openai_options.grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.model_box = self.choice(self.openai_options, "OpenAI model", self.openai_model, OPENAI_MODELS, 25)
        self.quality_box = self.choice(self.openai_options, "Quality", self.openai_quality,
                                       ("Low", "Medium", "High"), 8)
        self.gemini_options = ttk.Frame(self.api_options)
        self.gemini_options.grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.gemini_box = self.choice(self.gemini_options, "Gemini model", self.gemini_model,
                                      tuple(GEMINI_MODELS), 32)
        self.resolution_box = self.choice(self.gemini_options, "Native resolution", self.gemini_resolution,
                                          ("1K", "2K", "4K"), 6)
        ttk.Label(self.api_options, textvariable=self.model_hint, wraplength=840).grid(
            row=7, column=0, columnspan=3, sticky="w", pady=(3, 0)
        )
        for box in (self.model_box, self.gemini_box, self.quality_box, self.resolution_box, self.size_box):
            box.bind("<<ComboboxSelected>>", self.update_model_hint, add="+")
        for panel in (self.local_options, self.trace_options, self.api_options):
            panel.grid(row=0, column=0, sticky="ew")

        feedback = ttk.Frame(main)
        feedback.grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Label(feedback, textvariable=self.status, wraplength=740).grid(row=0, column=0, sticky="w")
        ttk.Label(feedback, textvariable=self.cost_summary).grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Button(feedback, text=tr("Costs…"), command=self.show_costs).grid(row=1, column=1, padx=6)
        self.previews = PreviewPair(main, 4, ("Source / generated image", "Artwork / SVG trace"))
        for pane in (self.previews.source, self.previews.depth):
            pane.canvas.configure(background=background)

        actions = ttk.Frame(main)
        actions.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.count_label = ttk.Label(actions, text=tr("Copies per combination"))
        self.count_label.pack(side="left", padx=(0, 4))
        self.count_box = ttk.Spinbox(actions, textvariable=self.count, from_=1, to=BATCH_LIMIT, width=3)
        self.count_box.pack(side="left", padx=(0, 8))
        self.generate = ttk.Button(actions, text=tr("Create artwork"), command=self.start, style="Accent.TButton")
        self.generate.pack(side="left", padx=(0, 6))
        self.save_buttons = []
        for ext, label in (("png", "Save PNG…"), ("svg", "Save artwork SVG…")):
            button = ttk.Button(actions, text=tr(label), command=lambda ext=ext: self.save(ext), state="disabled")
            button.pack(side="left", padx=(0, 6))
            self.save_buttons.append(button)
        self.save_pair_button = ttk.Button(actions, text=tr("Save artwork pair…"), command=self.save_pair)
        self.save_pair_button.pack(side="left", padx=(0, 6))
        self.save_all_button = ttk.Button(actions, text=tr("Save all PNG + SVG…"), command=self.save_all)
        self.save_all_button.pack(side="left", padx=(0, 6))
        self.stop_button = ttk.Button(actions, text=tr("Stop batch"), command=self.request_stop)
        self.stop_button.pack(side="left", padx=(0, 6))
        fullscreen_button(self.window, actions).pack(side="right")
        gallery = ttk.Frame(main)
        gallery.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.previous = ttk.Button(gallery, text=tr("← Previous"), command=lambda: self.navigate(-1))
        self.previous.pack(side="left", padx=(0, 6))
        self.next = ttk.Button(gallery, text=tr("Next →"), command=lambda: self.navigate(1))
        self.next.pack(side="left", padx=(0, 6))
        self.edit_border_button = ttk.Button(gallery, text=tr("Edit border…"), command=self.edit_border)
        self.edit_border_button.pack(side="left", padx=(0, 6))
        self.layer_button = ttk.Button(gallery, text=tr("Raised layers…"), command=self.open_layers)
        self.layer_button.pack(side="left", padx=(0, 6))
        self.sections_button = ttk.Button(gallery, text=tr("Vector sections…"), command=self.edit_sections)
        self.sections_button.pack(side="left", padx=(0, 6))
        self.adjust_result_button = ttk.Button(gallery, text=tr("Adjust placed design…"),
                                               command=self.adjust_placed_design)
        self.adjust_result_button.pack(side="left", padx=(0, 6))
        self.cut_button = ttk.Button(gallery, text=tr("Save laser cut SVG…"), command=self.save_cut)
        self.cut_button.pack(side="right")
        self.depth_button = ttk.Button(gallery, text=tr("Send to Depthmap Studio"), command=self.send_artwork)
        if self.send_to_depth is not None:
            self.depth_button.pack(side="right", padx=(0, 5))
        ttk.Label(gallery, textvariable=self.gallery_label, wraplength=540).pack(side="left")
        output_controls = ttk.Frame(main)
        output_controls.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(output_controls, text=tr("Open original AI images"), command=self.open_originals).pack(side="right")
        theme_selector(output_controls)
        self.background_toggle = ttk.Checkbutton(output_controls, text="Remove background → black",
                                                 variable=self.remove_background)
        self.background_toggle.pack(side="left")
        ttk.Button(output_controls, text=tr("Open artwork folder (PNG + SVG)"), command=self.open_created).pack(side="right")
        borders = ttk.Frame(main)
        borders.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.border_box = self.choice(borders, "Border shape", self.border_shape, BORDER_SHAPES, 16)
        self.border_box.bind("<<ComboboxSelected>>", lambda _event: self.update_border_fields())
        self.border_style_box = self.choice(borders, "Style", self.border_style, BORDER_STYLES, 14)
        self.border_placement_box = self.choice(borders, "Placement", self.border_placement, BORDER_PLACEMENTS, 14)
        ttk.Label(borders, text=tr("Width (px)")).pack(side="left", padx=(0, 4))
        self.border_width_box = ttk.Spinbox(borders, textvariable=self.border_width, from_=1, to=128, width=5)
        self.border_width_box.pack(side="left", padx=(0, 10))
        ttk.Label(borders, text=tr("Color")).pack(side="left", padx=(0, 4))
        self.border_color_box = ColorPicker(borders, self.border_color, BORDER_COLORS, "Artwork border color", width=9)
        self.border_color_box.pack(side="left")
        ttk.Label(main, text="Outside frame keeps the full image and expands the canvas. "
                  "Choose Integrated or Shape cutout only if you want to overlay or crop.").grid(
            row=9, column=0, columnspan=2, sticky="w", pady=(3, 0)
        )
        self.change_mode()
        self.refresh_costs()
        self.window.grab_set()

    def refresh_costs(self):
        if self.spending is None:
            self.cost_summary.set("Spending history unavailable. Check your provider billing for charges.")
            return
        try:
            batch = self.batch_folder.name if self.batch_folder else ""
            current, month, lifetime, unknown = self.spending.totals(batch)
            summary = f"Estimated USD · This batch {dollars(current)} · This month {dollars(month)} · All time {dollars(lifetime)}"
            if self.last_cost is not None:
                summary += f" · Last request {dollars(self.last_cost.nanodollars)}"
            if unknown:
                summary += f" · {unknown} unconfirmed"
            self.cost_summary.set(summary)
            if self.history_window is not None and self.history_window.winfo_exists():
                self.history_rows.delete(*self.history_rows.get_children())
                for started, provider, model, setting, item, amount, basis in self.spending.recent():
                    self.history_rows.insert("", "end", values=(started[:19].replace("T", " "), provider,
                                             model, setting, item, dollars(amount), basis))
        except sqlite3.Error:
            self.cost_summary.set("Could not read spending history. Check your provider billing.")

    def show_costs(self):
        if self.history_window is not None and self.history_window.winfo_exists():
            self.history_window.lift()
            self.refresh_costs()
            return
        dialog = self.history_window = tk.Toplevel(self.window)
        dialog.title(tr("Artwork Studio · Image spending"))
        dialog.transient(self.window)
        panel = ttk.Frame(dialog, padding=12)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, textvariable=self.cost_summary, wraplength=780).pack(anchor="w")
        ttk.Label(
            panel, wraplength=800,
            text="Recent 200 API requests on this PC, newest first. Totals include all tracked requests since "
                 "this feature was installed. Costs are estimates at standard USD rates, not invoices. Missing "
                 "usage uses the image-output estimate; unconfirmed charges are excluded. Local tools are free.",
        ).pack(anchor="w", pady=(5, 8))
        columns = ("Time (local)", "Provider", "Model", "Setting", "Item", "Est. USD", "Basis")
        table = ttk.Frame(panel)
        table.pack(fill="both", expand=True)
        self.history_rows = ttk.Treeview(table, columns=columns, show="headings", height=11)
        for column, width in zip(columns, (145, 90, 192, 60, 40, 72, 140)):
            self.history_rows.heading(column, text=column)
            self.history_rows.column(column, width=width)
        scroll = ttk.Scrollbar(table, command=self.history_rows.yview)
        self.history_rows.configure(yscrollcommand=scroll.set)
        self.history_rows.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        def close():
            dialog.destroy()
            self.history_window = None
            self.window.grab_set()

        ttk.Button(panel, text=tr("Close"), command=close).pack(anchor="e", pady=(6, 0))
        dialog.protocol("WM_DELETE_WINDOW", close)
        self.refresh_costs()
        dialog.grab_set()

    def prompt_color(self, background):
        rgb = self.window.winfo_rgb(background)
        return "#ffffff" if sum(rgb) < 3 * 32768 else "#202939"

    def change_pose_category(self, _event=None):
        poses = tuple(POSE_PRESETS[self.pose_category.get()])
        self.pose_box.configure(values=poses)
        self.pose.set(poses[0])

    def update_border_fields(self):
        state = "disabled" if self.busy or self.border_shape.get() == "None" else "!disabled"
        for widget in (self.border_width_box, self.border_color_box,
                       self.border_style_box, self.border_placement_box):
            widget.state([state])

    def border_settings(self):
        shape = self.border_shape.get()
        if shape == "None":
            return shape, 0, "", self.border_style.get(), self.border_placement.get()
        try:
            width = int(self.border_width.get())
            if not 1 <= width <= 128:
                raise ValueError
        except ValueError:
            raise ValueError("Enter a border width between 1 and 128 pixels.") from None
        return (shape, width, color_value(self.border_color.get(), BORDER_COLORS),
                self.border_style.get(), self.border_placement.get())

    def add_pose(self):
        line = POSE_PRESETS[self.pose_category.get()][self.pose.get()]
        existing = self.variations.get("1.0", "end-1c")
        if line in existing.splitlines():
            return
        self.variations.insert("end-1c", ("\n" if existing and not existing.endswith("\n") else "") + line)
        self.variations.see("end")

    @staticmethod
    def choice(parent, label, variable, values, width):
        ttk.Label(parent, text=tr(label)).pack(side="left", padx=(0, 4))
        box = ttk.Combobox(parent, textvariable=variable, values=values, state="readonly", width=width)
        box.pack(side="left", padx=(0, 10))
        return box

    def change_mode(self, _event=None):
        mode = self.mode.get()
        if mode != self.last_creator:
            self.background_choices[self.last_creator] = self.remove_background.get()
            self.remove_background.set(self.background_choices.get(mode, True))
            self.last_creator = mode
        for name, options in (("OpenAI", self.openai_options), ("Google Gemini", self.gemini_options)):
            if CLOUD.get(mode) == name:
                options.grid()
            else:
                options.grid_remove()
        if self.active_provider is not None:
            self.session_keys[self.active_provider] = self.key.get()
        self.active_provider = CLOUD.get(mode)
        self.key.set("")
        if self.active_provider:
            provider = self.active_provider
            self.key_label.set(f"{provider} key")
            try:
                value, saved = key_status(provider)
            except (OSError, ValueError):
                value, saved = "", False
                self.credential_status.set("Could not load the saved key. Re-enter it or select Forget key.")
            else:
                self.credential_status.set("Saved for this Windows account." if saved else "Not saved · API charges may apply.")
            self.key.set(self.session_keys.get(provider, value))
        self.style_box.configure(values=(*STYLES[mode], MULTIPLE))
        self.style.set(STYLES[mode][0])
        self.selected_styles = ()
        for visible, panel in ((mode == LOCAL, self.local_options), (mode == TRACE, self.trace_options),
                               (self.active_provider is not None, self.api_options)):
            if visible:
                panel.grid()
            else:
                panel.grid_remove()
        self.previews.set_images(self.source if mode == TRACE else None)
        self.show_current()
        self.set_busy(False)
        self.update_model_hint()
        self.status.set({
            LOCAL: "Generate editable patterns offline. No account or API key is needed.",
            TRACE: "Import images to trace. The entire image fits inside the selected size; background removal is optional.",
        }.get(mode, f"Only {self.active_provider} receives the prompt. SVG tracing runs locally."))

    def cloud_settings(self):
        if self.active_provider == "Google Gemini":
            return self.gemini_model.get(), self.gemini_resolution.get()
        if self.active_provider == "OpenAI":
            return self.openai_model.get(), self.openai_quality.get().lower()
        return None, None

    def update_model_hint(self, _event=None):
        if self.active_provider is None:
            return
        if self.active_provider == "Google Gemini":
            sizes = tuple(GEMINI_MODELS[self.gemini_model.get()][1])
            self.resolution_box.configure(values=sizes)
            if self.gemini_resolution.get() not in sizes:
                self.gemini_resolution.set("1K")
        else:
            qualities = ("Low", "Medium", "High")
            if self.openai_model.get() != "gpt-image-2":
                qualities += ("Xhigh", "Max")
            self.quality_box.configure(values=qualities)
            if self.openai_quality.get() not in qualities:
                self.openai_quality.set("High")
        model, setting = self.cloud_settings()
        price = output_estimate(model, setting, SIZES[self.size.get()])
        self.model_hint.set(f"{model_tip(model)}. Est. image output: ${price:.4f} USD each, "
                            "excluding input and reasoning. Rates checked Dec 7, 2026.")

    def entered_key(self):
        key = self.key.get().strip()
        if not key or not key.isascii() or any(character.isspace() for character in key):
            raise ValueError("Paste an API key as a single line.")
        return key

    def store_key(self):
        provider = self.active_provider
        try:
            save_key(provider, self.entered_key())
        except (OSError, ValueError) as error:
            messagebox.showerror("Save API key", str(error), parent=self.window)
            return
        self.credential_status.set(f"{provider} key saved for this Windows account.")

    def remove_key(self):
        provider = self.active_provider
        try:
            forget_key(provider)
        except OSError as error:
            messagebox.showerror("Forget API key", str(error), parent=self.window)
            return
        self.session_keys[provider] = ""
        self.key.set("")
        self.credential_status.set(f"{provider} key cleared from this app.")

    def open_prompts(self):
        try:
            PROMPT_FOLDER.mkdir(parents=True, exist_ok=True)
            os.startfile(PROMPT_FOLDER)
        except OSError as error:
            messagebox.showerror(tr("Open prompts folder"), str(error), parent=self.window)

    def open_created(self):
        try:
            saved = self.gallery[self.current].saved_path if self.gallery else None
            folder = saved.parent if saved else self.batch_folder or CREATED_FOLDER
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(folder)
        except OSError as error:
            messagebox.showerror("Open created images folder", str(error), parent=self.window)

    def open_originals(self):
        try:
            ORIGINALS_FOLDER.mkdir(parents=True, exist_ok=True)
            os.startfile(ORIGINALS_FOLDER)
        except OSError as error:
            messagebox.showerror(tr("Open original AI images"), str(error), parent=self.window)

    def pick_styles(self, _event=None):
        if self.style.get() != MULTIPLE:
            self.selected_styles = ()
            return
        dialog = tk.Toplevel(self.window)
        dialog.title(tr("Choose styles for the batch"))
        dialog.transient(self.window)
        content = ttk.Frame(dialog, padding=12)
        content.pack(fill="both", expand=True)
        choices = {}
        for index, style in enumerate(STYLES[self.mode.get()]):
            var = tk.BooleanVar(value=style in self.selected_styles)
            ttk.Checkbutton(content, text=style, variable=var).grid(
                row=index // 2, column=index % 2, sticky="w", padx=(0, 12)
            )
            choices[style] = var

        def close():
            dialog.destroy()
            self.window.grab_set()
            self.style.set(f"{len(self.selected_styles)} styles selected" if self.selected_styles
                           else STYLES[self.mode.get()][0])

        def apply():
            selected = tuple(style for style, var in choices.items() if var.get())
            if not selected:
                messagebox.showinfo("Artwork", "Select at least one style.", parent=dialog)
                return
            self.selected_styles = selected
            close()

        settings = ttk.Frame(content)
        settings.grid(row=(len(choices) + 1) // 2, column=0, sticky="w", pady=(8, 0))
        theme_selector(settings)
        ttk.Button(content, text=tr("Apply styles"), command=apply).grid(
            row=(len(choices) + 1) // 2, column=1, sticky="e", pady=(8, 0)
        )
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.grab_set()

    def import_image(self):
        selected = filedialog.askopenfilenames(parent=self.window, initialdir=str(self.folder),
                                               filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff")])
        if not selected:
            return
        self.sources = tuple(Path(path) for path in selected)
        self.folder = self.sources[0].parent
        self.source_label.configure(text=f"{len(self.sources)} image(s) selected")
        self.status.set("Choose one or more styles, then create artwork.")

    def import_local_design(self):
        from border_patterns import load_design
        path = filedialog.askopenfilename(parent=self.window, initialdir=str(self.folder),
                                          filetypes=[("Images and vectors", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.svg *.svgz")])
        if not path:
            return
        try:
            image = load_design(path)
        except (ValueError, OSError, RuntimeError, Image.DecompressionBombError) as error:
            messagebox.showerror("Add your design", str(error), parent=self.window)
            return
        self.set_local_design(image, Path(path).name)

    def use_local_photo(self):
        image = self.source.convert("RGBA")
        if self.source_alpha is not None:
            image.putalpha(self.source_alpha)
        image.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
        self.set_local_design(image, "Current photo")

    def set_local_design(self, image, name="No design loaded"):
        self.local_image = image
        self.motif_adjustments = {}
        self.local_name.set(name)
        self.update_motif_controls()
        self.status.set("Choose a placement, then click Create artwork." if image else "Imported design cleared.")

    def update_motif_controls(self):
        has_design = self.local_image is not None and not self.busy
        for widget in (self.placement_box, self.clear_design_button, self.adjust_design_button,
                       self.mandala_button, *self.motif_fields[:2]):
            widget.state(["!disabled" if has_design else "disabled"])
        repeating = self.motif_placement.get() in ("Ring", MANDALA)
        self.motif_fields[-1].state(["!disabled" if has_design and repeating else "disabled"])
        self.import_design_button.state(["disabled" if self.busy else "!disabled"])
        self.current_design_button.state(["!disabled" if self.source is not None and not self.busy else "disabled"])

    def motif_settings(self):
        if self.mode.get() != LOCAL or self.local_image is None:
            return None
        placement = self.motif_placement.get()
        try:
            scale = int(self.motif_scale.get())
            angle = int(self.motif_angle.get())
            repeats = int(self.motif_repeats.get()) if placement in ("Ring", MANDALA) else 8
            if not (5 <= scale <= 100 and -180 <= angle <= 180 and 2 <= repeats <= 16):
                raise ValueError
        except ValueError:
            raise ValueError("Use a size of 5–100%, rotation of −180 to 180°, and 2–16 ring copies.") from None
        return Motif(self.local_image, self.local_name.get(), placement, scale, angle, repeats,
                     **self.motif_adjustments)

    def adjust_design(self, *, placement=None):
        from motif_editor import MotifEditor
        try:
            motif = self.motif_settings()
        except ValueError as error:
            messagebox.showinfo("Adjust design", str(error), parent=self.window)
            return
        if motif is None:
            return
        if placement is not None:
            motif = replace(motif, placement=placement)
        size = SIZES[self.size.get()]
        ratio = min(1, 540/max(size))
        thumbnail = tuple(max(1, round(edge*ratio)) for edge in size)
        style = self.selected_styles[0] if self.selected_styles else self.style.get()
        background, _ = local_art(style, thumbnail, self.seed.get() or "composition-preview", self.remove_background.get())

        def apply(settings):
            for variable, value in ((self.motif_placement, settings.placement), (self.motif_scale, settings.scale),
                                    (self.motif_angle, settings.angle), (self.motif_repeats, settings.repeats)):
                variable.set(str(value))
            self.motif_adjustments = {name: getattr(settings, name) for name in
                                      ("x", "y", "stretch_x", "stretch_y", "bend", "flip_x", "flip_y",
                                       "rings", "mandala_style", "treatment")}
            self.update_motif_controls()
            self.status.set("Adjustments ready. Click Create artwork to render the PNG and SVG.")

        MotifEditor(self.window, motif, background, apply)

    def start(self):
        if self.busy:
            return
        mode, size = self.mode.get(), SIZES[self.size.get()]
        styles = self.selected_styles or (self.style.get(),)
        try:
            border = self.border_settings()
            motif = self.motif_settings()
        except ValueError as error:
            messagebox.showinfo("Artwork settings", str(error), parent=self.window)
            return
        key, prompt = "", ""
        variations = ("",)
        sources = self.sources or (self.source,)
        if mode == TRACE and sources[0] is None:
            messagebox.showinfo("Artwork", "Import an image first.", parent=self.window)
            return
        provider = CLOUD.get(mode)
        if provider:
            prompt = self.prompt.get("1.0", "end").strip()
            if not prompt:
                messagebox.showinfo("Artwork", "Describe the image first.", parent=self.window)
                return
            try:
                key = self.entered_key()
            except ValueError as error:
                messagebox.showinfo("Artwork", str(error), parent=self.window)
                return
            variations = tuple(line.strip() for line in self.variations.get("1.0", "end").splitlines()
                               if line.strip()) or ("",)
        try:
            copies = 1 if mode == TRACE else int(self.count.get())
            if not 1 <= copies <= BATCH_LIMIT:
                raise ValueError
        except ValueError:
            messagebox.showinfo("Artwork", f"Enter between 1 and {BATCH_LIMIT} copies.", parent=self.window)
            return
        subjects = sources if mode == TRACE else variations
        total = len(styles) * len(subjects) * copies
        if total > BATCH_LIMIT:
            messagebox.showinfo(
                "Artwork", f"This makes {total} images. Choose up to {BATCH_LIMIT} per batch.",
                parent=self.window,
            )
            return
        model, quality = self.cloud_settings()
        if provider and total > 1:
            estimate = total * output_estimate(model, quality, size)
            if not messagebox.askyesno(
                "Confirm image batch", f"Generate {total} images with {model}?\n\n"
                f"Estimated image output: ${estimate:.4f} USD total. Input and reasoning charges are extra.",
                parent=self.window,
            ):
                return
        if not self.confirm_leave():
            return
        detail = self.trace_detail.get()
        try:
            CREATED_FOLDER.mkdir(parents=True, exist_ok=True)
            prefix = f"Artwork-{datetime.now():%Y%m%d-%H%M%S}-"
            folder = Path(mkdtemp(prefix=prefix, dir=CREATED_FOLDER))
            originals = None
            if provider:
                originals = ORIGINALS_FOLDER / folder.name
                originals.mkdir(parents=True)
                self.archive_prompt(provider, prompt, styles, variations, copies, size, border, model, quality)
        except OSError as error:
            messagebox.showerror("Prepare artwork folders", str(error), parent=self.window)
            return
        self.gallery.clear()
        self.unsaved.clear()
        self.batch_folder = folder
        self.last_cost = None
        self.refresh_costs()
        self.current = 0
        self.previews.set_images(self.source if mode == TRACE else None)
        self.show_current()
        self.stop.clear()
        self.set_busy(True)
        self.stop_button.state(["!disabled"])
        self.status.set(f"Starting batch · {total} image(s)…")
        Thread(target=self.create, args=(mode, styles, size, self.seed.get(), key, prompt,
                                         subjects, copies, total, self.remove_background.get(), border,
                                          folder, originals, model, quality, detail, motif),
               daemon=True).start()
        self.window.after(75, self.check)

    def create(self, mode, styles, size, seed, key, prompt, subjects, copies, total, remove_background, border,
               folder, originals, model, quality, detail, motif=None):
        completed, errors, attempted = 0, [], 0
        prepared = None
        if motif is not None:
            try:
                self.results.put(("status", f"Preparing {motif.name} for composition and SVG…"))
                prepared = prepare_motif(motif, size, detail)
            except Exception as error:
                self.results.put(("done", (0, total, [str(error) or type(error).__name__], False)))
                return
        for subject in subjects:
            for style in styles:
                for copy in range(copies):
                    if self.stop.is_set():
                        self.results.put(("done", (completed, total, errors, True)))
                        return
                    attempted += 1
                    self.results.put(("status", f"Creating {attempted} of {total} · {style}…"))
                    name = f"artwork-{attempted:02d}"
                    output = folder / f"{name}.png"

                    def save_original(data, image_format):
                        suffix = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[image_format]
                        with atomic_output(originals / f"{name}.{suffix}") as file:
                            file.write_bytes(data)

                    def record_usage(payload, has_image):
                        cost = image_cost(CLOUD[mode], model, payload, has_image,
                                          output_estimate(model, quality, size))
                        try:
                            self.spending.finish(folder.name, attempted, cost)
                        except sqlite3.Error:
                            errors.append(f"Could not update spending history for image {attempted}.")
                        self.results.put(("cost", cost))

                    try:
                        metered = mode in CLOUD and self.spending is not None
                        if metered:
                            self.spending.begin(folder.name, attempted, CLOUD[mode], model, quality)
                            self.results.put(("cost", ImageCost(None, "Unconfirmed")))
                        art = self.create_one(mode, style, size, seed, key, prompt, subject, copy, remove_background,
                                              output, save_original if originals else None, model, quality, detail,
                                               record_usage if metered else None,
                                                preserve_aspect=border[0] != "None" and border[4] == "Outside frame")
                        if prepared is not None:
                            art = Composition(art, motif, detail).render(prepared)
                        if border[0] != "None":
                            art = framed_artwork(art, ArtFrame(*border))
                    except Exception as error:
                        errors.append(f"Image {attempted} ({style}): {str(error) or type(error).__name__}")
                        if mode in CLOUD:
                            self.results.put(("done", (completed, total, errors, False)))
                            return
                    else:
                        if art.warning:
                            errors.append(f"Image {attempted}: {art.warning}")
                        try:
                            save_art(output, art.image, art.svg)
                            if art.svg is not None:
                                save_art(output.with_suffix(".svg"), art.image, art.svg)
                            art = replace(art, saved_path=output)
                        except OSError as error:
                            errors.append(f"Automatic save failed: {error}. Use Save PNG to keep this image.")
                            self.results.put(("image", replace(art, saved_path=output) if output.is_file() else art))
                            self.results.put(("done", (completed + 1, total, errors, False)))
                            return
                        completed += 1
                        self.results.put(("image", art))
        self.results.put(("done", (completed, total, errors, False)))

    def create_one(self, mode, style, size, seed, key, prompt, subject, copy, remove_background,
                   output, save_original, model, quality, detail, record_usage=None, *, preserve_aspect=False):
        label = style
        warning = ""
        if mode == LOCAL:
            variation_seed = f"{seed}\n{copy + 1}" if seed and copy else seed
            image, svg = local_art(style, size, variation_seed, remove_background)
            source, preview = image, image
        elif mode == TRACE:
            if isinstance(subject, Path):
                with Image.open(subject) as photo:
                    oriented = ImageOps.exif_transpose(photo)
                    source = oriented.convert("RGB")
                    alpha = oriented.convert("RGBA").getchannel("A") if (
                        "A" in oriented.getbands() or "transparency" in oriented.info
                    ) else None
                label = f"{subject.name} · {style}"
            else:
                source = subject
                alpha = self.source_alpha
            source = ImageOps.contain(source, size, Image.Resampling.LANCZOS)
            if alpha is not None and alpha.getextrema()[0] < 255:
                alpha = alpha.resize(source.size, Image.Resampling.LANCZOS)
                foreground = (np.asarray(alpha) >= 128).astype(np.uint8) * 255
            else:
                foreground = self.art_foreground(source, None, keep_interior=True) if remove_background else None
            preview, svg = trace_art(source, style, source.size, foreground, detail, transparent=not remove_background)
            image = preview
        else:
            if subject:
                prompt = variation_prompt(prompt, subject)
                label = f"{style} · {subject}"
            image = source = cloud_art(CLOUD[mode], key, prompt, style, size,
                                       model=model, quality=quality, save_original=save_original, on_usage=record_usage,
                                       preserve_aspect=preserve_aspect)
            save_art(output, image, None)
            trace_style = "Black & white" if style in MONO_STYLES else "Detailed color"
            foreground = None
            if remove_background:
                try:
                    foreground = self.art_foreground(image, None)
                except (OSError, RuntimeError, ValueError) as error:
                    warning = f"Background removal failed; saved the generated image as returned. {error}"
            if foreground is not None:
                image = black_background(image, foreground)
            try:
                preview, svg = trace_art(source, trace_style, source.size, foreground, detail)
            except Exception as error:
                preview, svg = image, None
                warning = f"{warning} SVG conversion failed. The original and PNG were preserved: {error}".strip()
        return Artwork(label, source, preview, image, svg, warning)

    def art_foreground(self, image, alpha, *, keep_interior=False):
        if alpha is not None and alpha.getextrema()[0] < 255:
            mask = ImageOps.fit(alpha, image.size, Image.Resampling.NEAREST)
            return (np.asarray(mask) >= 128).astype(np.uint8) * 255
        if self.detector is None:
            from foreground import ForegroundEstimator

            self.detector = ForegroundEstimator(FOREGROUND_MODEL)
        mask = self.detector.predict(image)
        if not mask.any():
            raise ValueError("No subject was detected. Clear Remove background to keep the original image.")
        if keep_interior:
            import cv2
            outside = np.pad(mask, 1)
            cv2.floodFill(outside, None, (0, 0), 128)
            mask = np.where(outside[1:-1, 1:-1] == 128, 0, 255).astype(np.uint8)
        return mask

    @staticmethod
    def archive_prompt(provider, prompt, styles, variations, copies, size, border, model, quality):
        PROMPT_FOLDER.mkdir(parents=True, exist_ok=True)
        now = datetime.now().astimezone()
        path = PROMPT_FOLDER / f"{now:%Y%m%d-%H%M%S}-{token_hex(4)}.json"
        data = {
            "date": now.isoformat(), "provider": provider, "prompt": prompt, "size": list(size),
            "copies_per_combination": copies, "variations": [item for item in variations if item],
            "styles": {style: AI_STYLES[style] for style in styles},
            "border": dict(zip(("shape", "width_px", "color", "style", "placement"), border)),
        }
        setting_name = "native_resolution" if provider == "Google Gemini" else "quality"
        data.update(model=model, **{setting_name: quality})
        lines = [
            f"{provider} | {model}", data["date"], f"{setting_name}: {quality} | Output: {size[0]} × {size[1]}",
            f"Copies per combination: {copies}", "", "Original prompt:", prompt,
        ]
        for variation in variations:
            for style in styles:
                lines.extend(("", f"--- {style} ---", styled_prompt(variation_prompt(prompt, variation), style)))
        text_path = path.with_suffix(".txt")
        with atomic_output(path) as temp:
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            with atomic_output(text_path) as temp:
                temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            path.unlink(missing_ok=True)
            raise

    def check(self):
        try:
            event, payload = self.results.get_nowait()
        except Empty:
            self.window.after(75, self.check)
            return
        if event == "status":
            self.status.set(payload)
        elif event == "cost":
            self.last_cost = payload
            self.refresh_costs()
        elif event == "image":
            self.unsaved.add(len(self.gallery))
            self.gallery.append(payload)
            self.show_current(refresh=len(self.gallery) == 1)
        elif event == "done":
            completed, total, errors, stopped = payload
            self.refresh_costs()
            self.set_busy(False)
            self.status.set(f"{'Batch stopped' if stopped else 'Batch finished'} · {completed} of {total} image(s) ready. "
                            "Open Created Images for PNGs or Original AI Images for untouched AI files.")
            if errors:
                messagebox.showwarning("Artwork batch", "\n".join(errors), parent=self.window)
        elif event in ("border-edited", "border-opened", "sections-edited", "design-adjusted"):
            if event == "border-opened":
                self.gallery.append(payload)
                self.current = len(self.gallery) - 1
            else:
                self.gallery[self.current] = payload
                self.unsaved.add(self.current)
            self.show_current()
            self.set_busy(False)
            if event in ("sections-edited", "design-adjusted"):
                self.status.set(f"Saved a new PNG and SVG: {payload.saved_path.stem}")
            else:
                self.status.set("Border ready. Save PNG / SVG, or use Borders → Save editable border project.")
        elif event == "border-project-saved":
            self.unsaved.discard(self.current)
            self.show_current(refresh=False)
            self.set_busy(False)
            self.folder = payload.parent
            self.status.set(f"Saved editable border project: {payload.name}")
        else:
            self.set_busy(False)
            if event == "saved":
                destination, name = payload
                self.folder = destination
                self.gallery[:] = [replace(art, saved_path=destination / f"{name}-{index:02d}.png")
                                   for index, art in enumerate(self.gallery, 1)]
                self.unsaved.clear()
                self.show_current(refresh=False)
                self.status.set(f"Saved artwork files in {destination}")
            else:
                self.status.set("Export stopped.")
                messagebox.showerror("Save batch", payload, parent=self.window)
        if self.busy:
            self.window.after(75, self.check)

    def show_current(self, refresh=True):
        if not self.gallery:
            self.gallery_label.set("No artwork yet")
            return
        art = self.gallery[self.current]
        if refresh:
            self.previews.set_images(art.source)
            self.previews.depth.display(art.preview)
        pending = " · " + tr("Unsaved changes") if self.current in self.unsaved else ""
        self.gallery_label.set(f"{self.current + 1} / {len(self.gallery)} · {art.label}{pending}")

    def navigate(self, delta):
        target = self.current + delta
        if not self.busy and 0 <= target < len(self.gallery):
            self.current = target
            self.show_current()
            self.set_busy(False)

    def border_task(self, message, event, operation):
        self.set_busy(True)
        self.status.set(message)
        def work():
            try:
                self.results.put((event, operation()))
            except Exception as error:
                self.results.put(("error", str(error) or type(error).__name__))
        Thread(target=work, daemon=True).start()
        self.window.after(75, self.check)

    def open_layers(self):
        if not self.busy and self.gallery:
            from layer_relief import LayerReliefWindow, artwork_masks
            art = self.gallery[self.current]
            names, mask = artwork_masks(art)
            LayerReliefWindow(self.window, art.image.size, names, mask, lambda: art.preview,
                              self.batch_folder or self.folder)

    def edit_sections(self):
        if self.busy or not self.gallery:
            return
        from artwork import render_art_svg
        from vector_sections import VectorSectionEditor

        art = self.gallery[self.current]
        base = art.unframed or art
        if not base.svg:
            return
        def apply(vector):
            def render():
                svg = vector.export()
                preview = render_art_svg(svg, base.image.size)
                result = replace(base, image=preview, preview=preview, svg=svg, composition=None)
                if art.frame is not None:
                    result = framed_artwork(result, art.frame)
                return self.save_revision(art, result, "sections")
            self.border_task("Rendering and saving vector sections…", "sections-edited", render)
        try:
            VectorSectionEditor(self.window, base.image, base.svg, apply)
        except (ValueError, SyntaxError) as error:
            messagebox.showerror("Vector sections", str(error), parent=self.window)

    def save_revision(self, previous, result, label):
        folder = self.batch_folder or (previous.saved_path.parent if previous.saved_path else CREATED_FOLDER)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"artwork-{self.current+1:02d}-{label}-{token_hex(4)}.png"
        save_art(path.with_suffix(".svg"), result.image, result.svg)
        save_art(path, result.image, None)
        return replace(result, saved_path=path)

    def adjust_placed_design(self):
        if self.busy or not self.gallery:
            return
        from motif_editor import MotifEditor
        art = self.gallery[self.current]
        composition = art.composition
        if composition is None:
            return

        def apply(motif):
            def render():
                prepared = prepare_motif(motif, composition.base.image.size, composition.detail)
                result = replace(composition, motif=motif).render(prepared)
                if art.frame is not None:
                    result = framed_artwork(result, art.frame)
                return self.save_revision(art, result, "design")
            self.border_task("Rendering the adjusted design…", "design-adjusted", render)

        MotifEditor(self.window, composition.motif, composition.base.image, apply)

    def edit_border(self):
        if self.busy or not self.gallery:
            return
        art = self.gallery[self.current]
        base = art.unframed or art
        initial = art.frame or ArtFrame()
        ArtFrameEditor(self.window, base.image, initial, lambda frame: self.border_task(
            "Rendering edited border…", "border-edited", lambda: framed_artwork(art, frame),
        ))

    def save_editable(self):
        if self.busy or not self.gallery:
            return
        path = filedialog.asksaveasfilename(parent=self.window, initialdir=str(self.folder),
                                            initialfile="artwork.kwframe", defaultextension=".kwframe",
                                            filetypes=[("Editable artwork border", "*.kwframe")])
        if not path:
            return
        if Path(path).suffix.lower() != ".kwframe":
            messagebox.showinfo("Border project", "Choose a filename ending in .kwframe.", parent=self.window)
            return
        art = self.gallery[self.current]
        def save():
            write_artwork_project(Path(path), art)
            return Path(path)
        self.border_task("Saving editable artwork…", "border-project-saved", save)

    def open_editable(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(parent=self.window, initialdir=str(self.folder),
                                          filetypes=[("Editable artwork border", "*.kwframe")])
        if not path:
            return
        def load():
            label, frame, image, preview, svg, saved = load_frame_project(Path(path), include_composition=True)
            composition = None
            if saved is not None:
                base_label, pattern, pattern_svg, motif, detail = saved
                composition = Composition(Artwork(base_label, pattern, pattern, pattern, pattern_svg), motif, detail)
            return framed_artwork(Artwork(label, image, preview, image, svg, composition=composition), frame)
        self.border_task("Opening editable artwork…", "border-opened", load)

    def set_busy(self, busy):
        self.busy = busy
        self.update_motif_controls()
        state = "disabled" if busy else "!disabled"
        for widget in (self.mode_box, self.style_box, self.size_box, self.seed_box, self.import_button,
                       self.key_box, self.store_button, self.forget_button, self.pose_category_box,
                       self.pose_box, self.pose_add, self.background_toggle, self.border_box, self.generate,
                       self.detail_box, self.model_box, self.quality_box, self.gemini_box, self.resolution_box):
            widget.state([state])
        self.update_border_fields()
        self.count_box.state(["disabled" if busy or self.mode.get() == TRACE else "!disabled"])
        self.prompt.configure(state="disabled" if busy else "normal")
        self.variations.configure(state="disabled" if busy else "normal")
        for button in (*self.save_buttons, self.save_pair_button, self.save_all_button,
                       self.edit_border_button, self.layer_button):
            button.state(["disabled" if busy or not self.gallery else "!disabled"])
        for index in (0, 1):
            self.border_menu.entryconfigure(index, state="disabled" if busy or not self.gallery else "normal")
        self.border_menu.entryconfigure(2, state="disabled" if busy else "normal")
        if self.gallery and self.gallery[self.current].svg is None:
            self.save_buttons[1].state(["disabled"])
        self.sections_button.state(["!disabled" if not busy and self.gallery and self.gallery[self.current].svg
                                    else "disabled"])
        self.adjust_result_button.state(["!disabled" if not busy and self.gallery
                                         and self.gallery[self.current].composition else "disabled"])
        has_cut = self.gallery and self.gallery[self.current].frame is not None
        self.cut_button.state(["disabled" if busy or not has_cut else "!disabled"])
        self.depth_button.state(["disabled" if busy or not self.gallery else "!disabled"])
        self.previous.state(["disabled" if busy or self.current == 0 else "!disabled"])
        self.next.state(["disabled" if busy or self.current + 1 >= len(self.gallery) else "!disabled"])
        self.stop_button.state(["disabled"])

    def request_stop(self):
        self.stop.set()
        self.stop_button.state(["disabled"])
        self.status.set("Stopping after the current image…")

    def save_all(self):
        if self.busy or not self.gallery:
            return
        path = self.artwork_filename(self.current)
        if path is None:
            return
        self.set_busy(True)
        self.status.set("Saving PNG and SVG pairs…")
        Thread(target=self.write_all, args=(path, tuple(self.gallery)), daemon=True).start()
        self.window.after(75, self.check)

    def write_all(self, path, gallery):
        try:
            destination = Path(mkdtemp(prefix=f"{path.stem}-", dir=path.parent))
            for index, art in enumerate(gallery, 1):
                save_named_artwork(destination / f"{path.stem}-{index:02d}.png", art)
        except (OSError, ValueError) as error:
            self.results.put(("error", f"Could not finish saving the batch: {error}"))
        else:
            self.results.put(("saved", (destination, path.stem)))

    def artwork_filename(self, index):
        art = self.gallery[index]
        name = art.saved_path.stem if art.saved_path else f"artwork-{index + 1:02d}"
        chosen = filedialog.asksaveasfilename(
            parent=self.window, title=tr("Choose a name for the artwork files"),
            initialdir=str(self.folder), initialfile=f"{name}.png", defaultextension=".png",
            filetypes=[("PNG + SVG + KWFRAME", "*.png")], confirmoverwrite=False,
        )
        if not chosen:
            return None
        path = Path(chosen)
        if path.suffix.lower() != ".png":
            messagebox.showerror(tr("Save artwork pair…"), tr("Choose a filename ending in .png."),
                                 parent=self.window)
            return None
        return path

    def save_pair(self, index=None):
        if self.busy or not self.gallery:
            return False
        index = self.current if index is None else index
        art = self.gallery[index]
        if art.svg is None and not messagebox.askokcancel(
                tr("Save artwork pair…"), tr("No SVG is available. Save the PNG and editable project?"),
                parent=self.window):
            return False
        path = self.artwork_filename(index)
        if path is None:
            return False
        try:
            save_named_artwork(path, art)
        except (OSError, ValueError) as error:
            messagebox.showerror(tr("Save artwork pair…"), str(error), parent=self.window)
            return False
        self.gallery[index] = replace(art, saved_path=path)
        self.unsaved.discard(index)
        self.folder = path.parent
        self.show_current(refresh=False)
        self.status.set(tr("Saved artwork files: {name}").format(name=path.stem))
        return True

    def confirm_leave(self):
        if self.busy:
            self.window.bell()
            return False
        if not self.unsaved:
            return True
        choice = messagebox.askyesnocancel(
            tr("Save artwork changes?"),
            tr("Would you like to save your changes before leaving?\n\n"
               "Yes: Choose a name for each unsaved artwork.\n"
               "No: Continue without saving a named copy.\n"
               "Cancel: Keep working."),
            default="yes", parent=self.window,
        )
        if choice is not True:
            return choice is False
        return all(self.save_pair(index) for index in sorted(self.unsaved))

    def save(self, extension):
        if self.busy or not self.gallery:
            return
        art = self.gallery[self.current]
        if extension == "svg" and art.svg is None:
            return
        chosen = filedialog.asksaveasfilename(
            parent=self.window, initialdir=str(self.folder), initialfile=f"artwork.{extension}",
            defaultextension=f".{extension}", filetypes=[(extension.upper(), f"*.{extension}")],
        )
        if not chosen:
            return
        path = Path(chosen)
        try:
            if path.suffix.lower() != f".{extension}":
                raise ValueError(f"Choose a filename ending in .{extension}.")
            save_art(path, art.image, art.svg)
        except (OSError, ValueError) as error:
            messagebox.showerror("Save artwork", str(error), parent=self.window)
            return
        self.folder = path.parent
        self.status.set(f"Saved {path.name}.")

    def save_cut(self):
        if self.busy or not self.gallery:
            return
        art = self.gallery[self.current]
        if art.frame is None:
            return
        opening = messagebox.askyesnocancel(
            "Laser cut type",
            "Cut a standalone frame with an inner opening?\n\n"
            "Yes: cut the inner opening and the outer frame.\n"
            "No: cut only the outer outline of the artwork.",
            parent=self.window,
        )
        if opening is None:
            return
        width = simpledialog.askfloat("Laser cut size", "Finished cut width (mm):",
                                      initialvalue=100, minvalue=1, maxvalue=2000, parent=self.window)
        if width is None:
            return
        try:
            geometry = art.frame.geometry(art.unframed.image.size)
            svg = cut_svg(art.image.size, art.frame.shape, art.frame.width, width, opening, geometry)
            selected = filedialog.asksaveasfilename(
                parent=self.window, initialdir=str(self.batch_folder or self.folder),
                initialfile="frame-cut.svg" if opening else "artwork-cut.svg", defaultextension=".svg",
                filetypes=[("Laser cut SVG", "*.svg")],
            )
            if not selected:
                return
            path = Path(selected)
            if path.suffix.lower() != ".svg":
                raise ValueError("Choose a filename ending in .svg.")
            save_art(path, art.image, svg)
        except (OSError, ValueError) as error:
            messagebox.showerror("Save laser cut SVG", str(error), parent=self.window)
            return
        self.status.set(f"Saved {path.name} · {width:g} mm wide · {'Inner and outer' if opening else 'Outer'} cut.")

    def send_artwork(self):
        if self.busy or not self.gallery or self.send_to_depth is None:
            return
        if not self.confirm_leave():
            return
        art = self.gallery[self.current]
        folder = self.batch_folder or self.folder
        source = art.saved_path or folder / f"artwork-{self.current + 1:02d}.png"
        alpha = art.image.getchannel("A") if "A" in art.image.getbands() else None
        if alpha is not None and alpha.getextrema()[0] == 255:
            alpha = None
        self.destroy()
        self.send_to_depth(source, art.image.convert("RGB"), alpha)

    def close(self):
        if self.confirm_leave():
            self.destroy()

    def destroy(self):
        self.key.set("")
        self.session_keys.clear()
        self.window.destroy()
