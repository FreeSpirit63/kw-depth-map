# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import LANGUAGES, load_language, save_language, tr

from dataclasses import asdict
from datetime import datetime
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
import webbrowser
from urllib.parse import quote
from zipfile import BadZipFile

import cv2
import numpy as np
from PIL import Image, ImageOps, ImageTk

from app_updates import AppUpdates
from depth_models import DA3_SMALL, DEFAULT_MODEL, MODELS
from depth_edits import apply_edits, masked_depth
from depth_optimize import apply_correction
from depth_output import APP_CREATOR, APP_NAME, APP_VERSION, IMAGE_FORMATS, VECTOR_STYLES, Refinement, render_image
from depth_quality import AUTO_QUALITY
from home_art import illustrations
from image_preview import PreviewPair
from window_view import ModelInstallCancelled, ModelInstallRequest, fullscreen_button, theme_selector


APP_DIR = Path(__file__).resolve().parent
GPU_RUNTIME = APP_DIR / "runtime" / "depthstudio-gpu"
if (GPU_RUNTIME / "ready").is_file():
    sys.path.insert(0, str(GPU_RUNTIME))

MODEL_DIR = APP_DIR / "model"
BUNDLED_MODELS = {
    name: directory for name, directory in ((DEFAULT_MODEL, MODEL_DIR), (DA3_SMALL, MODEL_DIR / "da3-small"))
    if (directory / MODELS[name].weights).is_file()
}
FOREGROUND_MODEL = MODEL_DIR / "isnet-general-use.onnx"
MODEL_CACHE = APP_DIR / "downloaded-models" if (MODEL_DIR / "model.safetensors").is_file() else None
THEME_FILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DepthMapStudio" / "theme.txt"
DONATION_SEEN = THEME_FILE.with_name("welcome-donation-seen")
DONATION_URL = "https://www.paypal.com/donate/?hosted_button_id=YEUXRNRSJSDFS"
CONTACT_EMAIL = "best@kauwow.de"
LEGAL_NOTICE = (
    "KWDepthmapStudio is provided “as is” and “as available,” without express or implied warranties "
    "to the extent permitted by applicable law. You are responsible for checking generated results "
    "and deciding whether they are suitable for your intended use.\n\n"
    "To the extent permitted by applicable law, the developer and distributor are not liable for "
    "losses or damages arising from use of, or inability to use, the software, including lost data, "
    "interrupted work, and indirect or consequential damages. Nothing in this notice limits "
    "mandatory consumer rights or excludes liability that cannot lawfully be excluded."
)
QUALITY = {
    "Standard (518 px)": 518,
    "Balanced (798 px)": 798,
    "High (1036 px)": 1036,
    "Ultra (1288 px)": 1288,
    "Maximum (1540 px)": 1540,
}
PASSES = ("Single pass", "Flip ensemble", "Flip + multiscale", "Tiled high detail", AUTO_QUALITY)
NATIVE_PASSES = (*PASSES[:2], AUTO_QUALITY)
NATIVE_RESOLUTION = "Model default"
PRESETS = {
    "Best quality (auto)": ("Ultra (1288 px)", AUTO_QUALITY, Refinement(auto_correct=True)),
    "Quick preview": ("Standard (518 px)", PASSES[0], Refinement(guide_strength=0)),
    "Everyday": ("High (1036 px)", PASSES[0], Refinement()),
    "Fine detail": (
        "Ultra (1288 px)", PASSES[2], Refinement(guide_strength=45, sharpening=35),
    ),
    "Maximum detail": (
        "Maximum (1540 px)", PASSES[2], Refinement(guide_strength=45, sharpening=45),
    ),
    "Crisp edges": (
        "High (1036 px)", PASSES[1],
        Refinement(guide_strength=65, guide_radius=5, sharpening=45),
    ),
    "Smooth relief": (
        "High (1036 px)", PASSES[1], Refinement(guide_strength=15, smoothing=1.6),
    ),
    "Soft gradients": (
        "Balanced (798 px)", PASSES[1],
        Refinement(guide_strength=10, smoothing=3, trim=0, gamma=1.15),
    ),
    "High contrast": (
        "High (1036 px)", PASSES[1],
        Refinement(guide_strength=35, trim=1.5, black=5, white=95),
    ),
}
REFINEMENT_CONTROLS = (
    ("guide_strength", "Photo edge strength (%)", 0, 100, 5),
    ("guide_radius", "Edge radius (px)", 1, 64, 1),
    ("smoothing", "Smoothing (px)", 0.0, 12.0, 0.5),
    ("sharpening", "Sharpening (%)", 0, 200, 5),
    ("trim", "Tail clip (%)", 0.0, 10.0, 0.1),
    ("gamma", "Gamma", 0.2, 4.0, 0.1),
    ("black", "Black point (%)", 0, 99, 1),
    ("white", "White point (%)", 1, 100, 1),
)
VECTOR_CONTROLS = (
    ("levels", "Contour levels", 2, 48, 1),
    ("simplify", "Simplify (px)", 0.0, 12.0, 0.5),
    ("min_area", "Minimum area (px²)", 0, 10000, 5),
)
THEMES = {
    "Light": ("#edf0f5", "#ffffff", "#202939", "#c9d0dc", "#285da8", "#dce4f1", "#687386"),
    "Dark": ("#202733", "#151b24", "#edf2fa", "#49576c", "#3b68b1", "#354156", "#a1adbf"),
}


class DepthMapApp:
    def __init__(self, root):
        self.root = root
        self.source = self.image = self.estimator = None
        self.alpha = self.foreground = self.foreground_estimator = None
        self.map_foreground = self.last_depth_folder = None
        self.base_key = self.base_depth = self.base_foreground = None
        self.strokes = ()
        self.correction = None
        self.relief_preferences = {}
        self.estimator_key = None
        self.inference_key = self.prediction = None
        self.refinement_key = self.depth = None
        self.results = Queue()
        self.busy = False
        self.artwork_studio = None
        self.job_buttons = []
        self.settings_widgets = []
        self.numeric = {}
        self.custom_quality = "High (1036 px)"
        self.quality = tk.StringVar(value=self.custom_quality)
        self.model = tk.StringVar(value=DEFAULT_MODEL)
        self.model_hint = tk.StringVar()
        self.quality_report = tk.StringVar(value="Auto quality has not run on this image.")
        self.preset = tk.StringVar(value="Everyday")
        self.applying_preset = False
        self.passes = tk.StringVar(value=PASSES[0])
        self.image_style = tk.StringVar(value=IMAGE_FORMATS[0])
        self.vector_style = tk.StringVar(value=VECTOR_STYLES[0])
        self.invert = tk.BooleanVar()
        self.auto_correct = tk.BooleanVar()
        self.remove_background = tk.BooleanVar(value=True)
        self.theme = tk.StringVar(value=self.load_theme())
        root.studio_theme = self.theme, self.change_theme
        self.status = tk.StringVar()
        self.after_depth = None
        self.style = ttk.Style(root)
        self.style.theme_use("clam")

        root.title(f"{APP_NAME} v{APP_VERSION}")
        for icon in (APP_DIR / "KW-DepthmapStudio.ico", APP_DIR / "installer" / "KW-DepthmapStudio.ico"):
            if icon.is_file():
                root.iconbitmap(default=str(icon))
                break
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-o>", lambda _event: self.open_image())
        root.bind("<Control-Return>", lambda _event: self.start_job(None))
        root.bind("<Control-s>", lambda _event: self.save_project())
        menu = tk.Menu(root)
        self.updates = AppUpdates(root, lambda: not self.busy and root.grab_current() is None, self.close)
        self.file_menu = tk.Menu(menu, tearoff=False)
        self.file_menu.add_command(label=tr("Home"), command=self.show_home)
        self.file_menu.add_command(label=tr("Open image…"), command=self.open_image, accelerator="Ctrl+O")
        self.file_menu.add_command(label=tr("Open project…"), command=self.open_project)
        self.file_menu.add_command(label=tr("Save project…"), command=self.save_project, accelerator="Ctrl+S",
                                   state="disabled")
        self.file_menu.add_separator()
        self.file_menu.add_command(label=tr("Artwork studio…"), command=self.open_artwork)
        self.file_menu.add_command(label=tr("Border studio…"), command=self.open_border)
        menu.add_cascade(label=tr("File"), menu=self.file_menu)
        update_menu = tk.Menu(menu, tearoff=False)
        update_menu.add_command(label=tr("Check for updates…"), command=self.updates.check)
        update_menu.add_command(label=tr("Update source…"), command=self.updates.configure)
        menu.add_cascade(label=tr("Updates"), menu=update_menu)
        support_menu = tk.Menu(menu, tearoff=False)
        support_menu.add_command(label=tr("Donate with PayPal…"), command=self.show_donation_dialog)
        menu.add_cascade(label=tr("Support"), menu=support_menu)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label=tr("About, contact & legal…"), command=self.show_contact_help)
        help_menu.add_command(label=tr("Third-party credits & licenses…"), command=self.show_credits)
        menu.add_cascade(label=tr("Help"), menu=help_menu)
        language_menu = tk.Menu(menu, tearoff=False)
        self.language_choice = tk.StringVar(root, value=load_language())
        for code, name in LANGUAGES.items():
            language_menu.add_radiobutton(label=name, value=code, variable=self.language_choice,
                                          command=self.change_language)
        menu.add_cascade(label=tr("Language / Sprache"), menu=language_menu)
        root.configure(menu=menu)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        main = ttk.Frame(root, padding=14)
        self.workspace = main
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure((0, 1), weight=1, uniform="preview")
        main.rowconfigure(2, weight=1)

        heading = ttk.Frame(main)
        heading.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.home_button = ttk.Button(heading, text=tr("← Home"), command=self.show_home)
        self.home_button.pack(side="left", padx=(0, 10))
        ttk.Label(heading, text=APP_NAME, font=("Segoe UI", 15, "bold")).pack(side="left")
        theme_selector(heading)
        fullscreen_button(root, heading).pack(side="right", padx=(0, 10))

        toolbar = ttk.Frame(main)
        toolbar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.open_button = ttk.Button(toolbar, text=tr("Open image…"), command=self.open_image)
        self.open_button.pack(side="left")
        self.source_label = ttk.Label(toolbar, text=tr("No image selected"), width=47)
        self.source_label.pack(side="left", padx=8)
        self.optimize_button = ttk.Button(toolbar, text=tr("Optimize Depth Map…"), command=self.open_optimizer, state="disabled")
        self.optimize_button.pack(side="left")
        preset_box = ttk.Combobox(toolbar, textvariable=self.preset, values=tuple(PRESETS),
                                  width=16, state="readonly")
        preset_box.pack(side="right")
        ttk.Label(toolbar, text=tr("Preset")).pack(side="right", padx=(0, 6))
        preset_box.bind("<<ComboboxSelected>>", self.apply_preset)
        self.settings_widgets.append(preset_box)

        self.previews = PreviewPair(main, row=3)
        self.depth_preview = self.previews.depth
        tabs = ttk.Notebook(main)
        tabs.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.build_settings(tabs)
        refinement_variables = [self.numeric[key] for key, *_ in REFINEMENT_CONTROLS]
        for variable in (self.quality, self.passes, self.invert, self.auto_correct, *refinement_variables):
            variable.trace_add("write", self.mark_custom)

        actions = ttk.Frame(main)
        actions.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        for text, kind in (
            ("Update preview", None),
            ("Export PNG…", "PNG"),
            ("Export SVG…", "SVG"),
        ):
            button = ttk.Button(actions, text=text, command=lambda kind=kind: self.start_job(kind),
                                state="disabled", style="Accent.TButton" if kind is None else "TButton")
            button.pack(side="left", padx=(0, 8))
            self.job_buttons.append(button)
        self.depth_buttons = [self.optimize_button]
        for label, command in (
            ("Edit depth & mask…", self.open_editor), ("Compare…", self.open_comparison),
            ("Relief / STL…", self.open_relief),
        ):
            button = ttk.Button(actions, text=tr(label), command=command, state="disabled")
            button.pack(side="left", padx=(0, 8))
            self.depth_buttons.append(button)
        background = ttk.Checkbutton(actions, text=tr("Remove background"), variable=self.remove_background,
                                     command=self.change_background)
        background.pack(side="right")
        self.settings_widgets.append(background)
        ttk.Label(main, textvariable=self.status, wraplength=730).grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(7, 0)
        )
        self.build_home()
        self.apply_theme()
        self.update_model_controls()
        self.report(tr("Open a photo, update the preview, then export PNG or SVG."))
        root.update_idletasks()
        self.workspace_minimum = (root.winfo_reqwidth(), root.winfo_reqheight())
        self.show_home()
        if (APP_DIR / "runtime" / "pythonw.exe").is_file():
            root.after_idle(self.show_donation_welcome)

    def show_contact_help(self):
        dialog = tk.Toplevel(self.root)
        dialog.title(f"About {APP_NAME}")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        panel = ttk.Frame(dialog, padding=18)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=f"{APP_NAME} v{APP_VERSION}", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(panel, text=f"Creator and owner: {APP_CREATOR}").pack(anchor="w", pady=(8, 2))
        contact = ttk.Frame(panel)
        contact.pack(fill="x")
        email = ttk.Entry(contact, width=25)
        email.insert(0, CONTACT_EMAIL)
        email.state(["readonly"])
        email.pack(side="left")
        ttk.Button(contact, text=tr("Email"), command=lambda: webbrowser.open(f"mailto:{CONTACT_EMAIL}")).pack(
            side="left", padx=(6, 0)
        )
        ttk.Label(panel, text=tr("Warranty and liability"), font=("Segoe UI", 11, "bold")).pack(
            anchor="w", pady=(14, 4)
        )
        ttk.Label(panel, text=LEGAL_NOTICE, wraplength=450, justify="left").pack(anchor="w")
        actions = ttk.Frame(panel)
        actions.pack(fill="x", pady=(12, 0))
        theme_selector(actions)
        close_button = ttk.Button(actions, text=tr("Close"), command=dialog.destroy)
        close_button.pack(side="left")
        ttk.Button(actions, text=tr("Third-party credits & licenses…"), command=self.show_credits).pack(
            side="left", padx=(8, 0)
        )
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.grab_set()
        close_button.focus_set()

    def show_credits(self):
        title = tr("Third-party credits & licenses…")
        parent = self.root.grab_current() or self.root
        try:
            notices = (APP_DIR / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            messagebox.showerror(title, str(error), parent=parent)
            return
        dialog = tk.Toplevel(parent)
        dialog.title(title)
        dialog.transient(parent)
        panel = ttk.Frame(dialog, padding=12)
        panel.pack(fill="both", expand=True)
        text = ScrolledText(panel, wrap="word", width=76, height=25, font=("Segoe UI", 10))
        text.insert("1.0", notices)
        text.configure(state="disabled")
        text.pack(fill="both", expand=True)
        controls = ttk.Frame(panel)
        controls.pack(fill="x", pady=(8, 0))
        ttk.Button(controls, text=tr("Open license folder"), command=lambda: self.open_license_folder(dialog)).pack(
            side="left"
        )
        ttk.Button(controls, text=tr("Close"), command=dialog.destroy).pack(side="right")
        dialog.bind("<Escape>", lambda _event: dialog.destroy())

    @staticmethod
    def open_license_folder(parent):
        try:
            os.startfile(APP_DIR / "licenses")
        except OSError as error:
            messagebox.showerror(tr("Open license folder"), str(error), parent=parent)

    def show_donation_welcome(self):
        try:
            DONATION_SEEN.parent.mkdir(parents=True, exist_ok=True)
            DONATION_SEEN.touch(exist_ok=False)
        except OSError:
            # Claim the one-time popup before opening it, even across simultaneous launches.
            return
        self.show_donation_dialog()

    def show_donation_dialog(self):
        welcome = tk.Toplevel(self.root)
        welcome.title(f"Support {APP_NAME}")
        welcome.transient(self.root)
        welcome.resizable(False, False)
        panel = ttk.Frame(welcome, padding=18)
        panel.grid(sticky="nsew")
        ttk.Label(panel, text="Enjoying KWDepthmapStudio?", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(
            panel, wraplength=350, justify="left",
            text="If the app helps with your projects, you can support its development with a PayPal donation. "
                 "Suggested amounts are $5 to $25 USD, or whatever you wish. Donations are optional.",
        ).pack(anchor="w", pady=(8, 14))
        buttons = ttk.Frame(panel)
        buttons.pack(fill="x")
        theme_selector(buttons)

        def donate():
            if webbrowser.open(DONATION_URL, new=2):
                welcome.destroy()
            else:
                messagebox.showinfo("PayPal donations", DONATION_URL, parent=welcome)

        ttk.Button(buttons, text=tr("Donate with PayPal"), command=donate, style="Accent.TButton").pack(
            side="left", padx=(0, 8)
        )
        close_button = ttk.Button(buttons, text=tr("Close now"), command=welcome.destroy)
        close_button.pack(side="left")
        welcome.bind("<Escape>", lambda _event: welcome.destroy())
        welcome.grab_set()
        close_button.focus_set()

    def build_home(self):
        self.home = ttk.Frame(self.root, padding=(26, 20))
        self.home.columnconfigure(0, weight=1)
        self.home.rowconfigure(2, weight=1)
        heading = ttk.Frame(self.home)
        heading.grid(row=0, column=0, sticky="ew")
        ttk.Label(heading, text=APP_NAME, font=("Segoe UI", 25, "bold")).pack(side="left")
        ttk.Label(heading, text=f"v{APP_VERSION}", style="Home.Muted.TLabel").pack(
            side="left", padx=(9, 0), pady=(9, 0)
        )
        theme_selector(heading)
        ttk.Label(self.home, text=f"Created and owned by {APP_CREATOR} · Choose a tool or open a saved project.",
                  style="Home.Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(3, 15)
        )
        tools = ttk.Frame(self.home)
        tools.grid(row=2, column=0, sticky="nsew")
        tools.columnconfigure((0, 1, 2, 3), weight=1, uniform="home")
        tools.rowconfigure((0, 1), weight=1, uniform="home")
        self.launch_buttons = []
        self.home_illustrations = [ImageTk.PhotoImage(image.resize((176, 58), Image.Resampling.LANCZOS))
                                   for image in illustrations()]
        for index, (title, detail, label, action) in enumerate((
            ("Depth Maps", "Turn a photo into a depth map. Refine and export PNG or contour SVG.",
             "Create a depth map", self.show_workspace),
            ("Artwork Studio", "Create or trace images, design mandalas, and export laser cut paths.",
             "Create artwork", self.open_artwork),
            ("Relief / STL", "Build a 3D relief from a depth map. Inspect, adjust, and export it.",
             "Build a relief",
             lambda: self.launch_depth_tool("Relief / STL", self.open_relief)),
            ("Depth & Mask Editing", "Paint local depth corrections and clean up the foreground mask.",
             "Edit depth or mask",
             lambda: self.launch_depth_tool("Depth & Mask Editing", self.open_editor)),
            ("Model Comparison", "Compare depth models side by side and inspect where they disagree.",
             "Compare models",
             lambda: self.launch_depth_tool("Model Comparison", self.open_comparison)),
            ("Open Project", "Resume a saved project with its image, edits, and relief settings.",
             "Browse projects…", self.open_project),
            ("Border Studio", "Design standalone frames with patterns, finishes, and custom sizes.",
             "Create a border", self.open_border),
            ("Bas-Relief", "Shape portraits, raise lettering from logos, and keep texture separate.",
             "Create a bas-relief", lambda: self.launch_depth_tool("Bas-Relief", self.open_bas_relief)),
        )):
            row, column = divmod(index, 4)
            card = ttk.Frame(tools, padding=12, style="Home.Card.TFrame")
            card.grid(row=row, column=column, sticky="nsew", padx=4, pady=4)
            card.columnconfigure(0, weight=1)
            card.rowconfigure(2, weight=1)
            illustration = self.home_illustrations[2 if index == 7 else index]
            ttk.Label(card, image=illustration, anchor="center",
                      style="Home.CardText.TLabel").grid(row=0, column=0, sticky="ew", pady=(0, 8))
            ttk.Label(card, text=tr(title), style="Home.CardTitle.TLabel", wraplength=190).grid(
                row=1, column=0, sticky="w")
            ttk.Label(card, text=tr(detail), style="Home.CardText.TLabel", wraplength=190).grid(
                row=2, column=0, sticky="nw", pady=(4, 8)
            )
            button = ttk.Button(card, text=tr(label), command=action,
                                style="Accent.TButton" if index == 0 else "TButton")
            button.grid(row=3, column=0, sticky="ew")
            self.launch_buttons.append(button)
        feedback = ttk.Frame(self.home, padding=(4, 8, 4, 0))
        feedback.grid(row=3, column=0, sticky="ew")
        ttk.Label(feedback, text=tr("Have an idea for the app?"), font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Label(feedback, text=CONTACT_EMAIL, style="Home.Muted.TLabel").pack(side="left", padx=8)
        self.suggestions_button = ttk.Button(feedback, text=tr("Email a suggestion…"), command=self.email_suggestion)
        self.suggestions_button.pack(side="right")
        ttk.Label(self.home, textvariable=self.updates.status, style="Home.Muted.TLabel").grid(
            row=4, column=0, sticky="w", pady=(6, 0)
        )

    def email_suggestion(self):
        subject = quote(f"{APP_NAME} v{APP_VERSION} suggestion")
        url = f"mailto:{CONTACT_EMAIL}?subject={subject}"
        try:
            if webbrowser.open(url):
                return
        except OSError:
            pass
        messagebox.showinfo("Email a suggestion", f"Send your suggestion to {CONTACT_EMAIL}.", parent=self.root)

    def show_home(self):
        if self.busy:
            return
        self.workspace.grid_remove()
        self.home.grid(row=0, column=0, sticky="nsew")
        self.home.update_idletasks()
        self.root.minsize(self.home.winfo_reqwidth(), self.home.winfo_reqheight())

    def show_workspace(self):
        self.home.grid_remove()
        self.workspace.grid()
        self.root.minsize(*self.workspace_minimum)

    def launch_depth_tool(self, title, open_tool):
        if self.busy:
            return
        if self.depth is not None:
            open_tool()
            return
        if self.image is None and not self.open_image():
            return
        self.show_workspace()
        self.start_job(None, after_depth=open_tool)
        if self.busy:
            self.report(f"Preparing depth for {title}…")

    def build_settings(self, tabs):
        quality = ttk.Frame(tabs, padding=10)
        refine = ttk.Frame(tabs, padding=10)
        export = ttk.Frame(tabs, padding=10)
        activity = ttk.Frame(tabs, padding=10)
        for tab, title in (
            (quality, "AI quality"), (refine, "Refinement"),
            (export, "Image & vector"), (activity, "Activity"),
        ):
            tabs.add(tab, text=tr(title))

        model_box = self.choice(quality, 0, 0, "Depth model", self.model, tuple(MODELS), width=40)
        model_box.bind("<<ComboboxSelected>>", self.update_model_controls)
        ttk.Label(quality, textvariable=self.model_hint, wraplength=690).grid(
            row=1, column=0, columnspan=4, sticky="w", padx=4, pady=(3, 7)
        )
        self.resolution_box = self.choice(quality, 2, 0, "AI resolution", self.quality, tuple(QUALITY))
        self.passes_box = self.choice(quality, 2, 2, "Passes", self.passes, PASSES)
        ttk.Label(quality, wraplength=690,
                  text=tr("Auto quality compares predictions and checks whether tile detail agrees with the full image.")).grid(
                  row=3, column=0, columnspan=4, sticky="w", padx=4, pady=(6, 0)
        )
        ttk.Label(quality, textvariable=self.quality_report, wraplength=700).grid(
            row=4, column=0, columnspan=4, sticky="w", padx=4, pady=(5, 0)
        )

        defaults = Refinement()
        for index, spec in enumerate(REFINEMENT_CONTROLS):
            self.number(refine, index // 2, index % 2 * 2, spec, getattr(defaults, spec[0]))
        invert_box = ttk.Checkbutton(refine, text=tr("Invert near/far"), variable=self.invert)
        invert_box.grid(row=4, column=0, sticky="w", padx=4)
        auto = ttk.Checkbutton(refine, text=tr("Auto-correct depth"), variable=self.auto_correct)
        auto.grid(row=4, column=1, sticky="w", padx=4)
        reset = ttk.Button(refine, text=tr("Reset refinement"), command=self.reset_refinement)
        reset.grid(row=4, column=2, sticky="w", padx=4)
        self.settings_widgets.extend((invert_box, auto, reset))
        ttk.Label(
            refine, wraplength=690,
            text="Use photo edges to keep boundaries crisp. Adjust smoothing, sharpening, "
                 "and tones, then update the preview without running the model again.",
        ).grid(row=5, column=0, columnspan=4, sticky="w", padx=4, pady=(6, 0))

        self.choice(export, 0, 0, "PNG / preview style", self.image_style, IMAGE_FORMATS)
        self.choice(export, 0, 2, "SVG style", self.vector_style, VECTOR_STYLES)
        for index, (spec, default) in enumerate(zip(VECTOR_CONTROLS, (8, 1.5, 24))):
            self.number(export, 1 + index // 2, index % 2 * 2, spec, default)
        ttk.Label(
            export, wraplength=690,
            text="Remove background replaces the detected background with solid black. "
                 "Clear it to keep the full depth map.",
        ).grid(row=3, column=0, columnspan=4, sticky="w", pady=8)
        artwork_button = ttk.Button(export, text=tr("Open artwork studio…"), command=self.open_artwork)
        artwork_button.grid(row=4, column=0, columnspan=4, sticky="w", padx=4)
        self.settings_widgets.append(artwork_button)

        self.log = tk.Text(activity, height=7, width=72, wrap="word", state="disabled",
                           borderwidth=0, padx=6, pady=4)
        scrollbar = ttk.Scrollbar(activity, command=self.log.yview)
        self.log.configure(yscrollcommand=scrollbar.set)
        self.log.pack(side="left", expand=True, fill="both")
        scrollbar.pack(side="right", fill="y")

    def choice(self, parent, row, col, label, variable, values, width=21):
        ttk.Label(parent, text=tr(label)).grid(row=row, column=col, sticky="w", padx=4, pady=2)
        box = ttk.Combobox(parent, textvariable=variable, values=values, width=width, state="readonly")
        box.grid(row=row, column=col + 1, sticky="w", padx=(0, 14), pady=2)
        self.settings_widgets.append(box)
        return box

    def number(self, parent, row, col, spec, default):
        key, label, low, high, step = spec
        variable = tk.StringVar(value=str(default))
        self.numeric[key] = variable
        ttk.Label(parent, text=tr(label)).grid(row=row, column=col, sticky="w", padx=4, pady=2)
        box = ttk.Spinbox(parent, from_=low, to=high, increment=step, width=8,
                          textvariable=variable)
        box.grid(row=row, column=col + 1, sticky="w", padx=(0, 14), pady=2)
        self.settings_widgets.append(box)

    def numbers(self, specs):
        values = {}
        for key, label, low, high, step in specs:
            try:
                value = type(step)(self.numeric[key].get())
                if not low <= value <= high:
                    raise ValueError
            except ValueError:
                raise ValueError(f"{label} must be between {low} and {high}.") from None
            values[key] = value
        return values

    def reset_refinement(self):
        self.set_refinement(Refinement())
        self.report("Refinement reset. Update the preview to see the change.")

    def set_refinement(self, settings):
        for key, *_ in REFINEMENT_CONTROLS:
            self.numeric[key].set(str(getattr(settings, key)))
        self.invert.set(settings.invert)
        self.auto_correct.set(settings.auto_correct)

    def apply_preset(self, _event):
        name = self.preset.get()
        if self.busy or name not in PRESETS:
            return
        resolution, passes, refinement = PRESETS[name]
        self.applying_preset = True
        try:
            self.custom_quality = resolution
            if MODELS[self.model.get()].custom_resolution:
                self.quality.set(resolution)
            self.passes.set(passes)
            self.set_refinement(refinement)
            self.update_model_controls()
        finally:
            self.applying_preset = False
        self.report(f"Applied preset: {name}.")
        if self.image is not None:
            self.start_job(None)

    def mark_custom(self, *_args):
        if not self.applying_preset:
            self.preset.set("Custom")

    def update_model_controls(self, _event=None):
        name = self.model.get()
        spec = MODELS[name]
        if name in BUNDLED_MODELS:
            availability = "Included with setup."
        else:
            availability = f"{spec.download_size} if not already downloaded."
        self.model_hint.set(f"{spec.description} {availability}")
        if spec.custom_resolution:
            self.resolution_box.configure(values=tuple(QUALITY))
            if self.quality.get() == NATIVE_RESOLUTION:
                self.quality.set(self.custom_quality)
            self.passes_box.configure(values=PASSES)
        else:
            if self.quality.get() in QUALITY:
                self.custom_quality = self.quality.get()
            self.resolution_box.configure(values=(NATIVE_RESOLUTION,))
            self.quality.set(NATIVE_RESOLUTION)
            self.passes_box.configure(values=NATIVE_PASSES)
            if self.passes.get() not in NATIVE_PASSES:
                self.passes.set(PASSES[1])
        self.resolution_box.state(["!disabled" if spec.custom_resolution else "disabled"])

    def change_language(self):
        previous = load_language()
        selected = self.language_choice.get()
        if selected == previous:
            return
        try:
            save_language(selected)
        except OSError as error:
            self.language_choice.set(previous)
            messagebox.showerror(tr("Could not save language"), str(error), parent=self.root)
            return
        messagebox.showinfo(tr("Language saved"),
                            tr("Restart KWDepthmapStudio to apply the selected language."),
                            parent=self.root)

    @staticmethod
    def load_theme():
        try:
            theme = THEME_FILE.read_text(encoding="utf-8").strip()
            if theme in THEMES:
                return theme
        except OSError:
            pass
        return "Light"

    def change_theme(self, _event):
        self.apply_theme()
        try:
            THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
            THEME_FILE.write_text(self.theme.get(), encoding="utf-8")
        except OSError:
            self.report("Theme changed for this session. The preference could not be saved.")

    def apply_theme(self):
        bg, panel, text, border, accent, hover, muted = THEMES[self.theme.get()]
        self.root.configure(background=bg)
        self.style.configure(".", background=bg, foreground=text, fieldbackground=panel,
                             bordercolor=border, lightcolor=border, darkcolor=border,
                             troughcolor=panel, selectbackground=accent, selectforeground="#ffffff",
                             insertcolor=text, arrowcolor=text, focuscolor=accent)
        self.style.map("TButton", background=[("active", hover)], foreground=[("disabled", muted)])
        self.style.configure("Home.Muted.TLabel", foreground=muted)
        self.style.configure("Home.Card.TFrame", background=panel, borderwidth=1, relief="solid")
        self.style.configure("Home.CardTitle.TLabel", background=panel, foreground=text,
                             font=("Segoe UI", 12, "bold"))
        self.style.configure("Home.CardText.TLabel", background=panel, foreground=muted)
        self.style.configure("Accent.TButton", background=accent, foreground="#ffffff",
                             padding=(12, 5))
        self.style.map("Accent.TButton",
                       background=[("disabled", bg), ("active", hover)],
                       foreground=[("disabled", muted), ("active", text)])
        self.style.map("TNotebook.Tab", background=[("selected", accent), ("active", hover)],
                       foreground=[("selected", "#ffffff")])
        self.style.map("TCombobox", fieldbackground=[("readonly", panel), ("disabled", bg)],
                       foreground=[("disabled", muted)])
        self.style.map("TSpinbox", fieldbackground=[("disabled", bg)],
                       foreground=[("disabled", muted)])
        self.root.option_add("*TCombobox*Listbox.background", panel)
        self.root.option_add("*TCombobox*Listbox.foreground", text)
        self.root.option_add("*TCombobox*Listbox.selectBackground", accent)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        # ttk styles are shared; classic Tk widgets and cached dropdowns need repainting.
        widgets = self.root.winfo_children()
        while widgets:
            widget = widgets.pop()
            widgets.extend(widget.winfo_children())
            if isinstance(widget, tk.Toplevel):
                widget.configure(background=bg)
            elif isinstance(widget, tk.Canvas):
                widget.configure(background=panel)
                widget.event_generate("<<StudioThemeChanged>>", when="tail")
            elif isinstance(widget, tk.Text):
                widget.configure(background=panel, foreground=text, selectbackground=accent,
                                 selectforeground="#ffffff", insertbackground=text)
            elif isinstance(widget, ttk.Combobox):
                popup = self.root.tk.call("ttk::combobox::PopdownWindow", widget)
                self.root.tk.call(
                    f"{popup}.f.l", "configure", "-background", panel, "-foreground", text,
                    "-selectbackground", accent, "-selectforeground", "#ffffff",
                )

    def report(self, text):
        self.status.set(text)
        self.log.configure(state="normal")
        self.log.insert("end", f"{datetime.now():%H:%M:%S}  {text}\n")
        if int(self.log.index("end-1c").split(".")[0]) > 200:
            self.log.delete("1.0", "2.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def open_image(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"),
                       ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with Image.open(path) as original:
                oriented = ImageOps.exif_transpose(original)
                image = oriented.convert("RGB")
                alpha = None
                if "A" in oriented.getbands() or "transparency" in oriented.info:
                    alpha = oriented.convert("RGBA").getchannel("A")
                    if alpha.getextrema()[0] == 255:
                        alpha = None
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            messagebox.showerror("Could not open image", str(error), parent=self.root)
            return
        self.set_source(Path(path), image, alpha)
        self.show_workspace()
        self.report(f"Opened {self.source.name} · {image.width} × {image.height} pixels.")
        return True

    def set_source(self, source, image, alpha):
        self.source, self.image, self.alpha = source, image, alpha
        self.foreground = self.map_foreground = self.last_depth_folder = None
        self.inference_key = self.prediction = None
        self.refinement_key = self.depth = None
        self.base_key = self.base_depth = self.base_foreground = None
        self.strokes = ()
        self.correction = None
        self.relief_preferences = {}
        self.quality_report.set("Auto quality has not run on this image.")
        self.source_label.configure(text=source.name)
        self.previews.set_images(image)
        self.set_busy(False)

    def current_settings(self):
        return {
            "model": self.model.get(), "quality": self.quality.get(), "passes": self.passes.get(),
            "png": self.image_style.get(), "svg": self.vector_style.get(),
            "background": self.remove_background.get(),
            "refinement": dict(self.numbers(REFINEMENT_CONTROLS), invert=self.invert.get(),
                               auto_correct=self.auto_correct.get()),
            "vector": self.numbers(VECTOR_CONTROLS),
        }

    @staticmethod
    def settings_key(settings):
        name = settings["model"]
        if name not in MODELS:
            raise ValueError("The project uses an unknown depth model.")
        quality, passes = settings["quality"], settings["passes"]
        if MODELS[name].custom_resolution:
            if quality not in QUALITY or passes not in PASSES:
                raise ValueError("The project contains an unsupported quality setting.")
        elif quality != NATIVE_RESOLUTION or passes not in NATIVE_PASSES:
            raise ValueError("The project contains an unsupported quality setting.")
        refinement = settings["refinement"]
        for key, label, low, high, step in REFINEMENT_CONTROLS:
            value = refinement[key]
            numeric_types = (int,) if type(step) is int else (int, float)
            if type(value) not in numeric_types or not low <= value <= high:
                raise ValueError(f"The project contains an invalid {label} setting.")
        if refinement["black"] >= refinement["white"]:
            raise ValueError("Black point must be lower than white point.")
        if (type(settings["background"]) is not bool or type(refinement["invert"]) is not bool
                or type(refinement.get("auto_correct", False)) is not bool):
            raise ValueError("The project contains invalid background or inversion settings.")
        return (name, QUALITY.get(quality), passes), Refinement(**refinement), settings["background"]

    def save_project(self):
        if self.busy or self.source is None:
            return
        from project_store import save_project

        try:
            settings = self.current_settings()
            self.settings_key(settings)
            path = filedialog.asksaveasfilename(
                parent=self.root, defaultextension=".kwdepth", filetypes=[("KW Depth project", "*.kwdepth")],
                initialdir=str(self.last_depth_folder or self.source.parent),
                initialfile=f"{self.source.stem}.kwdepth",
            )
            if not path:
                return
            path = Path(path)
            if path.suffix.lower() != ".kwdepth":
                raise ValueError("Choose a filename ending in .kwdepth.")
            cached = None
            if self.base_key is not None:
                (name, resolution, passes), refinement, background = self.base_key
                quality = next((label for label, size in QUALITY.items() if size == resolution),
                               NATIVE_RESOLUTION)
                cached = dict(model=name, quality=quality, passes=passes, background=background,
                              refinement=asdict(refinement))
            save_project(path, self.source, self.image, self.alpha, self.base_depth, self.foreground,
                         settings, self.strokes, self.relief_preferences, cached, self.correction)
            self.report(f"Project saved: {path.name}")
        except (OSError, ValueError) as error:
            messagebox.showerror("Save project", str(error), parent=self.root)

    def open_project(self):
        if self.busy:
            return
        from project_store import load_project

        path = filedialog.askopenfilename(parent=self.root,
                                         filetypes=[("KW Depth project", "*.kwdepth")])
        if not path:
            return
        try:
            source, image, alpha, base, mask, settings, strokes, relief, cached, correction = load_project(
                Path(path), include_optimization=True)
            current_key = self.settings_key(settings)
            cached_key = self.settings_key(cached) if cached is not None else None
            if settings["png"] not in IMAGE_FORMATS or settings["svg"] not in VECTOR_STYLES:
                raise ValueError("The project uses an unsupported export style.")
            for key, label, low, high, step in VECTOR_CONTROLS:
                value = settings["vector"][key]
                numeric_types = (int,) if type(step) is int else (int, float)
                if type(value) not in numeric_types or not low <= value <= high:
                    raise ValueError(f"The project contains an invalid {label} setting.")
            if not isinstance(relief, dict):
                raise ValueError("The project contains invalid relief settings.")
        except (OSError, ValueError, TypeError, KeyError, AttributeError, BadZipFile,
                Image.DecompressionBombError) as error:
            messagebox.showerror("Open project", str(error), parent=self.root)
            return
        self.set_source(source, image, alpha)
        self.show_workspace()
        self.strokes, self.foreground, self.relief_preferences = strokes, mask, relief
        self.correction = correction
        self.model.set(settings["model"])
        self.quality.set(settings["quality"])
        self.passes.set(settings["passes"])
        self.image_style.set(settings["png"])
        self.vector_style.set(settings["svg"])
        self.remove_background.set(settings["background"])
        self.set_refinement(current_key[1])
        for name, *_ in VECTOR_CONTROLS:
            self.numeric[name].set(str(settings["vector"][name]))
        self.update_model_controls()
        if base is not None and cached_key is not None:
            self.base_key, self.base_depth = cached_key, base
            self.base_foreground = mask if cached_key[2] else None
            self.show_cached_depth()
        note = " Update the preview to apply the saved settings." if cached_key != current_key else ""
        self.report(f"Opened project: {Path(path).name}.{note}")

    def show_cached_depth(self):
        base = apply_correction(self.base_depth, self.correction, self.base_key[1].invert)
        depth, foreground = apply_edits(base, self.base_foreground, self.strokes)
        self.depth, self.map_foreground = masked_depth(depth, foreground), foreground
        self.refinement_key = (self.base_key, self.strokes)
        style = self.image_style.get()
        self.depth_preview.display(render_image(self.depth, "8-bit grayscale" if style == IMAGE_FORMATS[0]
                                               else style, foreground))
        self.set_busy(False)

    def open_editor(self):
        if self.busy or self.base_depth is None:
            return
        from depth_edit_window import DepthEditWindow

        base = apply_correction(self.base_depth, self.correction, self.base_key[1].invert)
        DepthEditWindow(self.root, base, self.base_foreground, self.strokes,
                        THEMES[self.theme.get()][1], self.save_edits, self.show_workspace)

    def open_optimizer(self):
        if self.busy or self.base_depth is None:
            return
        from optimize_window import OptimizeWindow

        (model, size, _passes), refinement, _background = self.base_key
        def predict(crop, emit):
            return self.predict(crop, (model, min(size, 1036) if size else None, PASSES[0]), emit)
        def commit(result):
            delta = result.astype(np.int32) - self.base_depth
            self.correction = (-delta if refinement.invert else delta) if delta.any() else None
            self.show_cached_depth()
            self.report("Depth optimization applied. Existing brush and mask edits are preserved.")
        base = apply_correction(self.base_depth, self.correction, refinement.invert)
        OptimizeWindow(self.root, self.image, base, self.base_foreground, self.strokes, refinement.invert,
                       predict, commit, self.base_depth)

    def save_edits(self, strokes):
        self.strokes = strokes
        self.show_cached_depth()
        self.report(f"Applied {len(strokes)} depth/mask strokes.")

    def open_comparison(self):
        if self.busy or self.base_key is None:
            return
        from model_compare import ModelCompareWindow

        inference, refinement, _remove = self.base_key
        model, size, _passes = inference
        foreground = self.base_foreground

        def compare(name, emit):
            from depth_output import refine_depth

            resolution = (size or 1036) if MODELS[name].custom_resolution else None
            prediction = self.predict(self.image, (name, resolution, PASSES[0]), emit)
            return refine_depth(prediction, self.image, refinement, foreground)

        ModelCompareWindow(self.root, masked_depth(self.base_depth, foreground), compare,
                           THEMES[self.theme.get()][1], model, foreground)

    def change_background(self):
        if self.depth is not None:
            self.start_job(None)

    def detect_foreground(self):
        if self.foreground is None:
            if self.alpha is not None:
                self.foreground = cv2.compare(np.asarray(self.alpha), 128, cv2.CMP_GE)
            else:
                if self.foreground_estimator is None:
                    from foreground import ForegroundEstimator

                    self.foreground_estimator = ForegroundEstimator(FOREGROUND_MODEL)
                self.foreground = self.foreground_estimator.predict(self.image)
        return self.foreground

    def open_border(self):
        if self.busy:
            return
        from border_studio import BorderStudio

        folder = self.last_depth_folder or (self.source.parent if self.source else Path.home())
        BorderStudio(self.root, folder, THEMES[self.theme.get()][1])

    def open_artwork(self):
        if self.busy:
            return
        from artwork_window import ArtworkWindow

        if self.artwork_studio is not None and self.artwork_studio.window.winfo_exists():
            self.artwork_studio.window.lift()
            return
        folder = self.last_depth_folder or (self.source.parent if self.source else Path.home())
        self.artwork_studio = ArtworkWindow(self.root, THEMES[self.theme.get()][1], folder, self.image,
                                            self.alpha, self.depth_from_artwork)

    def depth_from_artwork(self, source, image, alpha):
        self.set_source(source, image, alpha)
        self.show_workspace()
        if alpha is not None:
            self.remove_background.set(True)
        self.start_job(None)

    def open_bas_relief(self):
        self.open_relief(bas_relief=True)

    def open_relief(self, *, bas_relief=False):
        if self.busy or self.depth is None:
            return
        from relief_window import ReliefWindow

        ReliefWindow(
            self.root, self.source, self.image, self.depth, self.map_foreground,
            lambda: self.map_foreground if self.map_foreground is not None else self.detect_foreground(),
            self.last_depth_folder or self.source.parent, THEMES[self.theme.get()][1],
            self.relief_preferences, alpha=self.alpha, bas_relief=bas_relief,
        )

    def choose_output(self, kind):
        options = ("PNG image", ".png") if kind == "PNG" else ("SVG vector", ".svg")
        label, extension = options
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=extension, filetypes=[(label, f"*{extension}")],
            initialdir=str(self.last_depth_folder or self.source.parent),
            initialfile=f"{self.source.stem}_depth{extension}",
        )
        if not path:
            return None
        output = Path(path)
        if output.suffix.lower() != extension:
            raise ValueError(f"Choose a filename ending in {extension}.")
        if output.exists() and Path(self.source).exists() and output.samefile(self.source):
            raise ValueError("Choose a different filename so the source image is preserved.")
        return output

    def start_job(self, kind, *, after_depth=None):
        if self.busy or self.image is None:
            return
        try:
            refinement = Refinement(**self.numbers(REFINEMENT_CONTROLS), invert=self.invert.get(),
                                    auto_correct=self.auto_correct.get())
            if refinement.black >= refinement.white:
                raise ValueError("Black point must be lower than white point.")
            vector = self.numbers(VECTOR_CONTROLS) if kind == "SVG" else {}
            output = self.choose_output(kind) if kind else None
            if kind and not output:
                return
        except (ValueError, OSError) as error:
            messagebox.showerror("Check settings", str(error), parent=self.root)
            return

        inference = (self.model.get(), QUALITY.get(self.quality.get()), self.passes.get())
        self.after_depth = after_depth
        self.set_busy(True)
        self.report("Preparing depth map…")
        Thread(
            target=self.process,
            args=(inference, refinement, self.image_style.get(), self.vector_style.get(),
                  vector, kind, output, self.remove_background.get()),
            daemon=True,
        ).start()
        self.root.after(75, self.check_results)

    def process(self, inference, refinement, image_style, vector_style, vector, kind, output,
                remove_background):
        try:
            from depth_output import refine_depth, render_image, save_image, save_svg

            foreground = None
            if remove_background:
                if self.foreground is None:
                    self.results.put(("progress", "Removing the photo background…"))
                foreground = self.detect_foreground()

            base_key = (inference, refinement, remove_background)
            base = self.base_depth
            if self.base_key != base_key:
                prediction = self.prediction
                if self.inference_key != inference:
                    prediction = self.predict(self.image, inference, self.results.put)
                    self.results.put(("prediction", (inference, prediction)))
                    self.results.put(("quality", getattr(self.estimator, "quality_note", "")))
                self.progress("Refining depth at the original resolution…")
                base = refine_depth(prediction, self.image, refinement, foreground, mask_output=False)
            settings = (base_key, self.strokes)
            depth, edited_mask = self.depth, self.map_foreground
            if self.refinement_key != settings:
                optimized = apply_correction(base, self.correction, refinement.invert)
                edited, edited_mask = apply_edits(optimized, foreground, self.strokes)
                depth = masked_depth(edited, edited_mask)
            preview_style = "8-bit grayscale" if image_style == IMAGE_FORMATS[0] else image_style
            preview = render_image(depth, preview_style, edited_mask)
            self.results.put(("preview", (settings, depth, preview, edited_mask, base, foreground)))

            if kind == "SVG":
                self.results.put(("progress", "Tracing SVG contours…"))
                save_svg(depth, output, vector_style, foreground=edited_mask, **vector)
            elif kind == "PNG":
                self.results.put(("progress", f"Saving {image_style} PNG…"))
                save_image(depth, output, image_style, edited_mask)
            status = f"Saved {output}." if output else "Preview updated."
            self.results.put(("done", (status, output)))
        except ModelInstallCancelled:
            self.results.put(("cancelled", "Model installation cancelled. No model was downloaded."))
        except Exception as error:
            text = str(error) or type(error).__name__
            if "CUDA out of memory" in text:
                text = "The GPU ran out of memory. Choose a smaller model or lower AI resolution."
            self.results.put(("error", text))

    def progress(self, text):
        self.results.put(("progress", text))

    def predict(self, image, inference, emit):
        name, size, passes = inference
        if self.estimator_key != name:
            from depth_map import DepthEstimator, checkpoint_path

            spec = MODELS[name]
            approved = False

            def notify_download():
                nonlocal approved
                if not approved:
                    request = ModelInstallRequest(name, spec.download_size)
                    emit(("install", request))
                    request.wait_for_approval()
                    approved = True
                emit(("progress", f"Downloading {name} ({spec.download_size}) for offline use…"))

            emit(("progress", f"Checking {name}…"))
            checkpoint = BUNDLED_MODELS.get(name)
            if checkpoint is None:
                checkpoint = checkpoint_path(spec, notify_download, MODEL_CACHE)
            self.estimator = self.estimator_key = None
            emit(("progress", f"Loading {name}…"))
            self.estimator = DepthEstimator(spec, checkpoint)
            self.estimator_key = name
        device = "NVIDIA GPU" if self.estimator.device.type == "cuda" else "CPU"
        emit(("progress", f"Estimating depth on the {device}…"))
        if passes == AUTO_QUALITY:
            emit(("progress", "Auto quality is checking alternate predictions. This can take longer…"))
        return self.estimator.predict(image, size, passes)

    def check_results(self):
        while True:
            try:
                event, payload = self.results.get_nowait()
            except Empty:
                self.root.after(75, self.check_results)
                return
            if event == "progress":
                self.report(payload)
            elif event == "install":
                payload.show(self.root)
            elif event == "prediction":
                self.inference_key, self.prediction = payload
            elif event == "quality":
                self.quality_report.set(payload or "Auto quality was not used for this prediction.")
                if payload:
                    self.report(payload)
            elif event == "preview":
                settings, self.depth, preview, self.map_foreground, self.base_depth, self.base_foreground = payload
                self.refinement_key = settings
                self.base_key = settings[0]
                self.depth_preview.display(preview)
                self.depth_preview.render_now()
            else:
                open_tool, self.after_depth = self.after_depth, None
                self.set_busy(False)
                if event == "error":
                    self.report(f"Failed: {payload}")
                    messagebox.showerror(APP_NAME, payload, parent=self.root)
                elif event == "cancelled":
                    self.report(payload)
                else:
                    status, output = payload
                    if output:
                        self.last_depth_folder = output.parent
                    self.report(status)
                    if open_tool is not None and self.depth is not None:
                        open_tool()
                return

    def set_busy(self, busy):
        self.busy = busy
        self.open_button.state(["disabled" if busy else "!disabled"])
        self.home_button.state(["disabled" if busy else "!disabled"])
        for button in self.launch_buttons:
            button.state(["disabled" if busy else "!disabled"])
        for widget in self.settings_widgets:
            widget.state(["disabled" if busy else "!disabled"])
        for button in self.job_buttons:
            button.state(["disabled" if busy or self.image is None else "!disabled"])
        for button in self.depth_buttons:
            button.state(["disabled" if busy or self.depth is None else "!disabled"])
        self.file_menu.entryconfigure(tr("Open image…"), state="disabled" if busy else "normal")
        self.file_menu.entryconfigure(tr("Home"), state="disabled" if busy else "normal")
        self.file_menu.entryconfigure(tr("Open project…"), state="disabled" if busy else "normal")
        self.file_menu.entryconfigure(tr("Artwork studio…"), state="disabled" if busy else "normal")
        self.file_menu.entryconfigure(tr("Border studio…"), state="disabled" if busy else "normal")
        self.file_menu.entryconfigure(tr("Save project…"), state="disabled" if busy or self.source is None else "normal")
        if not busy:
            self.update_model_controls()

    def close(self):
        if self.busy or self.updates.active:
            self.root.bell()
        else:
            studio = self.artwork_studio
            if studio is not None and studio.window.winfo_exists():
                if self.root.grab_current() not in (None, studio.window) or not studio.confirm_leave():
                    return
                studio.destroy()
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    DepthMapApp(root)
    root.mainloop()
