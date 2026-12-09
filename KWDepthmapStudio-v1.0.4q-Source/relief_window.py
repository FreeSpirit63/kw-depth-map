# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from dataclasses import asdict, replace
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk
import numpy as np

from bas_relief import (COIN, ILLUSTRATION, MODES, POLARITIES, PORTRAIT, PRESETS, PROFILES, STANDARD,
                        ReliefSurface, graphic_mask, make_surface)
from depth_output import APP_NAME, render_image, save_image
from relief_inspector import ReliefInspector
from relief_mesh import MATERIALS, MESH_QUALITY, MeshSettings, build_mesh, merge_depth, save_stl, subject_bounds
from relief_viewer import ReliefViewer
from window_view import fullscreen_button, theme_selector


class ReliefWindow:
    def __init__(self, parent, source, image, depth, foreground, find_subject, folder, background,
                 preferences=None, *, alpha=None, bas_relief=False, layered=False):
        self.source = source
        self.image = image
        self.depth = depth
        self.foreground = foreground
        self.alpha = alpha
        self.layered = layered
        self.find_subject = find_subject
        self.folder = Path(folder)
        self.preferences = {} if preferences is None else preferences
        self.adjustment_key = None
        self.comparison = None
        self.adjusted = depth
        self.adjusted_image = render_image(depth, "8-bit grayscale")
        self.results = Queue()
        self.busy = False
        self.widgets = []
        self.window = tk.Toplevel(parent)
        self.window.title(f"{APP_NAME} · " + tr("Bas-Relief" if bas_relief else "Relief / STL"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        main = ttk.Frame(self.window, padding=12)
        main.grid(sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=1)

        self.tabs = ttk.Notebook(main)
        self.tabs.grid(row=0, column=0, sticky="nsew")
        adjusted_tab = ttk.Frame(self.tabs, padding=6)
        adjusted_tab.rowconfigure(0, weight=1)
        adjusted_tab.columnconfigure(0, weight=1)
        self.tabs.add(adjusted_tab, text=tr("Adjusted depth map"))
        self.image_canvas = tk.Canvas(adjusted_tab, width=660, height=245, background=background,
                                     highlightthickness=0, borderwidth=0)
        self.image_canvas.grid(row=0, column=0, sticky="nsew")
        self.image_canvas.bind("<Configure>", self.show_adjusted)
        self.canvas_item = self.image_canvas.create_image(0, 0)
        ttk.Label(adjusted_tab, text=f"{image.width:,} × {image.height:,} px · 16-bit export").grid(
            row=1, column=0, pady=(4, 0)
        )
        self.viewer = ReliefViewer(self.tabs, background)
        self.tabs.add(self.viewer.frame, text=tr("3D viewer"))
        self.inspector = ReliefInspector(self.tabs, background)
        self.tabs.add(self.inspector.frame, text=tr("Inspection"))

        self.mix = tk.DoubleVar()
        self.mix_label = tk.StringVar(value="0% source")
        self.invert = tk.BooleanVar()
        adjustments = ttk.LabelFrame(main, text="1. Merge / adjust", padding=8)
        adjustments.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        adjustments.columnconfigure(1, weight=1)
        ttk.Label(adjustments, text=tr("Depth map")).grid(row=0, column=0, padx=(0, 6))
        slider = ttk.Scale(adjustments, variable=self.mix, from_=0, to=100, command=self.update_ratio)
        slider.grid(row=0, column=1, sticky="ew")
        ttk.Label(adjustments, text=tr("Source tones")).grid(row=0, column=2, padx=6)
        ttk.Label(adjustments, textvariable=self.mix_label, width=12).grid(row=0, column=3)
        invert_box = ttk.Checkbutton(adjustments, text=tr("Invert adjusted depth"), variable=self.invert)
        invert_box.grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
        self.widgets.extend((slider, invert_box))
        buttons = ttk.Frame(adjustments)
        buttons.grid(row=1, column=2, columnspan=2, sticky="e", pady=(5, 0))
        self.button(buttons, "Preview adjustment", lambda: self.start("preview"))
        self.button(buttons, "Convert & save PNG + STL", lambda: self.start("convert"))
        self.button(buttons, "Save adjusted PNG…", lambda: self.start("png"))
        self.tone_widgets = slider, invert_box
        self.surface_mode = tk.StringVar(value=PORTRAIT if bas_relief else STANDARD)
        self.surface_defaults = ReliefSurface()
        self.surface_fields = {name: tk.StringVar(value=str(getattr(self.surface_defaults, name)))
                               for name in ("smoothing", "texture", "polarity", "contrast", "profile", "edge_mm")}
        self.flat_background = tk.BooleanVar(value=True)
        if not layered:
            self.build_surface_controls(adjustments)

        self.material = tk.StringVar(value="Slate")
        self.size = tk.StringVar(value="100")
        self.height = tk.StringVar()
        self.base = tk.StringVar()
        self.quality = tk.StringVar(value="Fine detail" if bas_relief else "Fast / Light")
        self.cut = tk.BooleanVar()
        mesh = ttk.LabelFrame(main, text="2. 3D relief / STL", padding=8)
        mesh.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        material = self.choice(mesh, "Material", self.material, tuple(MATERIALS), 0, 0)
        material.configure(height=15)
        material.bind("<<ComboboxSelected>>", self.select_material)
        self.choice(mesh, "Mesh", self.quality, tuple(MESH_QUALITY), 0, 2)
        self.number(mesh, "Longest side (mm)", self.size, 1, 100, 1, 1, 0)
        self.number(mesh, "Relief (mm)", self.height, 0, 20, 0.1, 1, 2)
        self.number(mesh, "Base (mm)", self.base, 0.1, 20, 0.1, 1, 4)
        cut_box = ttk.Checkbutton(mesh, text=tr("Cut backing to subject outline"), variable=self.cut)
        cut_box.grid(row=2, column=0, columnspan=3, sticky="w", pady=(5, 0))
        self.widgets.append(cut_box)
        self.select_material()
        buttons = ttk.Frame(mesh)
        buttons.grid(row=2, column=3, columnspan=3, sticky="e", pady=(5, 0))
        self.button(buttons, "Build & view 3D", lambda: self.start("view"))
        self.button(buttons, "Save STL…", lambda: self.start("stl"))

        footer = ttk.Frame(main)
        footer.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.button(footer, "Output folder…", self.choose_folder)
        self.compare_original = tk.BooleanVar()
        self.compare_button = ttk.Checkbutton(footer, text=tr("Show original in 3D"), variable=self.compare_original,
                                               command=self.switch_comparison)
        if not layered:
            self.compare_button.pack(side="left", padx=5)
        self.compare_button.state(["disabled"])
        theme_selector(footer)
        fullscreen_button(self.window, footer).pack(side="right", padx=(5, 0))
        self.directory = tk.StringVar(value=str(self.folder))
        ttk.Label(footer, textvariable=self.directory, wraplength=425).pack(side="left", padx=4)
        self.status = tk.StringVar(value="Set the blend and inversion, then preview the adjustment before saving.")
        ttk.Label(main, textvariable=self.status, wraplength=690).grid(
            row=4, column=0, sticky="w", pady=(5, 0)
        )
        self.load_preferences(bas_relief)
        self.window.update_idletasks()
        self.window.grab_set()

    def choice(self, parent, label, variable, values, row, column):
        ttk.Label(parent, text=tr(label)).grid(row=row, column=column, sticky="w", padx=(0, 6))
        box = ttk.Combobox(parent, values=values, textvariable=variable, width=14, state="readonly")
        box.grid(row=row, column=column + 1, sticky="w", padx=(0, 10), pady=2)
        self.widgets.append(box)
        return box

    def number(self, parent, label, variable, minimum, maximum, step, row, column):
        ttk.Label(parent, text=tr(label)).grid(row=row, column=column, sticky="w", padx=(0, 6))
        box = ttk.Spinbox(parent, from_=minimum, to=maximum, increment=step, width=6,
                          textvariable=variable)
        box.grid(row=row, column=column + 1, sticky="w", padx=(0, 10), pady=2)
        self.widgets.append(box)

    def button(self, parent, label, action):
        button = ttk.Button(parent, text=tr(label), command=action)
        button.pack(side="left", padx=(0, 5))
        self.widgets.append(button)

    def update_ratio(self, text):
        self.mix_label.set(f"{float(text):.0f}% source")

    def build_surface_controls(self, parent):
        panel = ttk.Frame(parent)
        panel.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        picker = self.choice(panel, "Surface preset", self.surface_mode, MODES, 0, 0)
        picker.bind("<<ComboboxSelected>>", self.select_surface)
        self.photo_panel = ttk.Frame(panel)
        self.number(self.photo_panel, "Smoothing (%)", self.surface_fields["smoothing"], 0, 100, 5, 0, 0)
        self.number(self.photo_panel, "Photo texture (%)", self.surface_fields["texture"], 0, 100, 5, 0, 2)
        flat = ttk.Checkbutton(self.photo_panel, text=tr("Flatten background"), variable=self.flat_background)
        flat.grid(row=0, column=4, sticky="w")
        self.widgets.append(flat)
        self.coin_panel = ttk.Frame(panel)
        self.choice(self.coin_panel, "Raised marks", self.surface_fields["polarity"], POLARITIES, 0, 0)
        self.number(self.coin_panel, "Contrast (%)", self.surface_fields["contrast"], 1, 95, 5, 0, 2)
        self.choice(self.coin_panel, "Edge", self.surface_fields["profile"], PROFILES, 0, 4)
        self.number(self.coin_panel, "Edge width (mm)", self.surface_fields["edge_mm"], .01, 10, .05, 1, 0)
        self.surface_hint = tk.StringVar()
        ttk.Label(panel, textvariable=self.surface_hint, wraplength=690).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def update_surface_controls(self):
        if self.layered:
            return
        mode = self.surface_mode.get()
        self.photo_panel.grid_remove()
        self.coin_panel.grid_remove()
        if mode in PRESETS:
            self.photo_panel.grid(row=1, column=0, columnspan=2, sticky="w")
        elif mode == COIN:
            self.coin_panel.grid(row=1, column=0, columnspan=2, sticky="w")
        self.tone_widgets[0].state(["!disabled" if mode == STANDARD else "disabled"])
        self.tone_widgets[1].state(["disabled" if mode == COIN else "!disabled"])
        self.surface_hint.set({
            STANDARD: "Use the original depth map. Source tones blend in the photo’s brightness.",
            PORTRAIT: "Smooth small depth ripples. Photo texture starts at zero so shadows aren’t added as height.",
            ILLUSTRATION: "Preserve stronger contours with a small amount of adjustable photo texture.",
            COIN: "Raise the marks as a single layer. Use transparent artwork or a clean, contrasting background.",
        }[mode])

    def select_surface(self, _event):
        defaults = PRESETS.get(self.surface_mode.get())
        if defaults:
            for name, value in zip(("smoothing", "texture"), defaults):
                self.surface_fields[name].set(str(value))
        self.update_surface_controls()

    def surface_settings(self):
        mode = self.surface_mode.get()
        if mode == STANDARD:
            return ReliefSurface()
        if mode == COIN:
            return ReliefSurface(mode=mode, polarity=self.surface_fields["polarity"].get(),
                                 contrast=self.bounded(self.surface_fields["contrast"], int, "Mark contrast", 1, 95),
                                 profile=self.surface_fields["profile"].get(),
                                 edge_mm=self.bounded(self.surface_fields["edge_mm"], float, "Edge width", .01, 10, " mm"))
        return ReliefSurface(mode=mode, flat_background=self.flat_background.get(),
                             smoothing=self.bounded(self.surface_fields["smoothing"], int, "Surface smoothing", 0, 100),
                             texture=self.bounded(self.surface_fields["texture"], int, "Photo texture", 0, 100))

    def select_material(self, event=None):
        height, base, color = MATERIALS[self.material.get()]
        if not self.layered or event is None:
            self.height.set(str(height))
        self.base.set(str(base))
        if event is not None and self.viewer.mesh is not None:
            self.viewer.set_color(color)
            if self.comparison is not None:
                self.comparison = (*self.comparison[:2], color)
            self.status.set("Preview color updated. Rebuild the relief or save to use the new dimensions.")

    def load_preferences(self, bas_relief=False):
        settings = self.preferences
        for name, variable, values in (("material", self.material, MATERIALS),
                                       ("quality", self.quality, MESH_QUALITY)):
            value = settings.get(name)
            if isinstance(value, str) and value in values:
                variable.set(value)
        self.select_material()
        for name, variable in (("size", self.size), ("height", self.height), ("base", self.base)):
            value = settings.get(name)
            if type(value) in (float, int):
                variable.set(str(value))
        mix = settings.get("mix", 0)
        if type(mix) in (int, float) and 0 <= mix <= 100:
            self.mix.set(mix)
            self.update_ratio(mix)
        self.invert.set(settings.get("invert") is True)
        self.cut.set(settings.get("cut") is True)
        surface = settings.get("surface")
        if not self.layered and isinstance(surface, dict):
            mode = surface.get("mode")
            if mode in MODES and (mode != STANDARD or not bas_relief):
                self.surface_mode.set(mode)
                for name, variable in self.surface_fields.items():
                    value = surface.get(name)
                    choices = {"polarity": POLARITIES, "profile": PROFILES}.get(name)
                    if (choices and value in choices) or (not choices and type(value) in (int, float)):
                        variable.set(str(value))
                if type(surface.get("flat_background")) is bool:
                    self.flat_background.set(surface["flat_background"])
        self.update_surface_controls()

    def remember_preferences(self):
        try:
            settings = self.mesh_settings()
            surface = self.surface_settings()
        except ValueError:
            return
        self.preferences.update(
            material=self.material.get(), quality=self.quality.get(), size=settings.size,
            height=settings.relief, base=settings.base, cut=settings.cut, mix=self.mix.get(),
            invert=self.invert.get(), surface=asdict(surface),
        )

    def choose_folder(self):
        selected = filedialog.askdirectory(parent=self.window, initialdir=str(self.folder),
                                             mustexist=True)
        if selected:
            self.folder = Path(selected)
            self.directory.set(str(self.folder))

    def save_path(self, kind):
        ext = ".stl" if kind == "stl" else ".png"
        title = "Binary STL" if kind == "stl" else "16-bit PNG"
        suffix = "relief" if kind == "stl" else "adjusted_depth"
        chosen = filedialog.asksaveasfilename(
            parent=self.window, initialdir=str(self.folder), defaultextension=ext,
            initialfile=f"{self.source.stem}_{suffix}{ext}", filetypes=[(title, f"*{ext}")],
        )
        if not chosen:
            return None
        path = Path(chosen)
        if path.suffix.lower() != ext:
            raise ValueError(f"Choose a filename ending in {ext}.")
        if path.exists() and self.source.exists() and path.samefile(self.source):
            raise ValueError("Choose a filename different from the original photo.")
        return path

    @staticmethod
    def bounded(variable, convert, label, low, high, unit=""):
        try:
            value = convert(variable.get())
            if low <= value <= high:
                return value
        except ValueError:
            pass
        raise ValueError(f"{label} must be between {low} and {high}{unit}.")

    def mesh_settings(self):
        return MeshSettings(self.bounded(self.size, float, "Longest side", 1, 100, " mm"),
                            self.bounded(self.height, float, "Relief", 0, 20, " mm"),
                            self.bounded(self.base, float, "Base", .1, 20, " mm"),
                            MESH_QUALITY[self.quality.get()], self.cut.get())

    def start(self, kind):
        if self.busy:
            return
        try:
            surface = self.surface_settings()
            settings = self.mesh_settings() if kind in ("view", "stl", "convert") else None
            length = self.bounded(self.size, float, "Longest side", 1, 100, " mm") if surface.mode == COIN else None
            output = self.save_path(kind) if kind in ("stl", "png") else None
            if kind in ("stl", "png") and output is None:
                return
        except (ValueError, OSError) as error:
            messagebox.showerror("Check relief settings", str(error), parent=self.window)
            return
        self.set_busy(True)
        self.remember_preferences()
        if kind == "preview":
            self.status.set("Preparing adjusted depth preview…")
        else:
            self.status.set("Building relief…" if settings else "Saving adjusted depth map…")
        mix = round(self.mix.get()) / 100 if surface.mode == STANDARD else 0
        adjustment = (mix, self.invert.get() and surface.mode != COIN, surface, length, self.cut.get())
        color = MATERIALS[self.material.get()][2]
        Thread(target=self.process, args=(adjustment, settings, output, color, kind), daemon=True).start()
        self.window.after(50, self.check_result)

    def process(self, adjustment, settings, output, color, kind):
        try:
            mix, invert, surface, length, cut = adjustment
            foreground = self.foreground
            original = None
            if surface.mode == COIN:
                foreground = graphic_mask(self.image, self.alpha, surface.polarity, surface.contrast)
                cut_mask = np.where(foreground >= 128, 255, 0).astype(np.uint8) if cut else None
            else:
                if surface.mode in PRESETS and surface.flat_background and foreground is None:
                    foreground = self.find_subject()
                if surface.mode in PRESETS and surface.flat_background:
                    if foreground is not None and not foreground.any():
                        raise ValueError("No foreground was detected. Turn off Flatten background and try again.")
                cut_mask = (foreground if foreground is not None else self.find_subject()) if cut and settings else None
            adjusted = self.adjusted
            if adjustment != self.adjustment_key:
                if surface.mode == STANDARD:
                    adjusted = merge_depth(self.depth, self.image, self.foreground, mix, invert)
                else:
                    original = merge_depth(self.depth, self.image, self.foreground, 0, invert)
                    pixels_per_mm = None
                    if surface.mode == COIN and cut_mask is not None and not cut_mask.any():
                        raise ValueError("No raised marks found. Try lower mark contrast or opposite polarity.")
                    if length:
                        bounds = subject_bounds(self.depth.shape, cut_mask)
                        pixels_per_mm = max(bounds[2:]) / length
                    adjusted = make_surface(original, self.image, foreground, surface, pixels_per_mm)

            viewer = None
            saved = (output,) if output else ()
            if settings:
                mesh = build_mesh(adjusted, cut_mask, settings)
                preview = mesh if settings.resolution <= 112 else build_mesh(
                    adjusted, cut_mask, replace(settings, resolution=112)
                )
                dimensions = np.ptp(mesh.vertices[mesh.faces.ravel()], axis=0)
                original_preview = None
                if surface.mode != STANDARD:
                    if original is None:
                        original = merge_depth(self.depth, self.image, self.foreground, 0, invert)
                    original_preview = build_mesh(original, cut_mask, replace(settings, resolution=min(112, settings.resolution)))
                pieces = cv2.connectedComponents(mesh.cells.astype(np.uint8), connectivity=4)[0] - 1
                viewer = (preview, mesh, color, dimensions, len(mesh.faces), original_preview, pieces)
                if kind == "convert":
                    saved = self.save_pair(adjusted, mesh)
                elif output:
                    save_stl(mesh, output)
            elif output:
                save_image(adjusted, output, "16-bit grayscale")
            self.results.put(("done", (kind, adjustment, adjusted, viewer, saved)))
        except Exception as error:
            self.results.put(("error", str(error) or type(error).__name__))

    def save_pair(self, adjusted, mesh):
        stem = f"{self.source.stem}_adjusted_depth"
        count = 1
        while True:
            name = stem if count == 1 else f"{stem}_{count}"
            png, stl = self.folder / f"{name}.png", self.folder / f"{name}.stl"
            if not (png.exists() or stl.exists()):
                break
            count += 1
        with TemporaryDirectory(dir=self.folder, prefix="kw-convert-") as directory:
            staged_png = Path(directory) / "adjusted.png"
            staged_stl = Path(directory) / "adjusted.stl"
            save_image(adjusted, staged_png, "16-bit grayscale")
            save_stl(mesh, staged_stl)
            staged_png.rename(png)
            try:
                staged_stl.rename(stl)
            except OSError:
                png.unlink()
                raise
        return png, stl

    def check_result(self):
        try:
            event, payload = self.results.get_nowait()
        except Empty:
            self.window.after(50, self.check_result)
            return
        self.set_busy(False)
        if event == "error":
            self.status.set("Could not complete the operation.")
            messagebox.showerror("Relief / STL", payload, parent=self.window)
            return
        kind, adjustment, adjusted, viewer, saved = payload
        if adjustment != self.adjustment_key:
            self.adjusted_image = render_image(adjusted, "8-bit grayscale")
        self.adjustment_key, self.adjusted = adjustment, adjusted
        self.show_adjusted()
        if saved:
            self.folder = saved[0].parent
            self.directory.set(str(self.folder))
        names = " and ".join(path.name for path in saved)
        status = f"Saved {names}." if saved else "Adjusted depth map ready."
        if kind == "preview":
            status = "Adjusted depth preview updated. No files saved."
        if viewer:
            preview, mesh, color, dimensions, facets, original, pieces = viewer
            self.tabs.select(self.viewer.frame)
            self.viewer.show(preview, color)
            self.inspector.show(mesh)
            self.comparison = (original, preview, color) if original is not None else None
            self.comparison_boost = self.viewer.boost
            x, y, z = dimensions
            prefix = f"Saved {names} · " if saved else ""
            status = f"{prefix}{x:.1f} × {y:.1f} × {z:.2f} mm · {facets:,} triangles."
            if pieces > 1:
                status += f" {pieces} separate pieces."
        else:
            self.tabs.select(0)
            self.comparison = None
        self.compare_original.set(False)
        self.compare_button.state(["!disabled" if self.comparison is not None else "disabled"])
        self.status.set(status)

    def switch_comparison(self):
        if self.comparison is None:
            return
        original, current, color = self.comparison
        view = self.viewer
        yaw, pitch, zoom, pan = view.yaw, view.pitch, view.zoom, view.pan
        view.show(original if self.compare_original.get() else current, color)
        view.yaw, view.pitch, view.zoom, view.pan = yaw, pitch, zoom, pan
        # Both meshes must use the same height boost for a fair comparison.
        view.boost = self.comparison_boost
        self.tabs.select(view.frame)
        view.schedule()

    def show_adjusted(self, _event=None):
        width, height = self.image_canvas.winfo_width(), self.image_canvas.winfo_height()
        display = self.adjusted_image.copy()
        display.thumbnail((max(1, width), max(1, height)), Image.Resampling.BILINEAR)
        self.photo = ImageTk.PhotoImage(display)
        self.image_canvas.coords(self.canvas_item, width // 2, height // 2)
        self.image_canvas.itemconfigure(self.canvas_item, image=self.photo)

    def set_busy(self, busy):
        self.busy = busy
        for widget in self.widgets:
            widget.state(["disabled" if busy else "!disabled"])
        if not busy:
            self.update_surface_controls()
        self.compare_button.state(["disabled" if busy or self.comparison is None else "!disabled"])

    def close(self):
        if self.busy:
            self.window.bell()
        else:
            self.remember_preferences()
            self.window.destroy()
