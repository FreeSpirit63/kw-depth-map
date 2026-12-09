# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr
from window_view import confirm_editor_close

from dataclasses import replace
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageOps, ImageTk

from local_composition import (CONTROLS, MANDALA, MANDALA_STYLES, PLACEMENTS, TREATMENTS,
                               compose_raster, motif_geometry)


class MotifEditor:
    def __init__(self, parent, motif, background, apply):
        self.window = tk.Toplevel(parent)
        self.window.title(tr("Artwork Studio · Adjust design"))
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.request_close)
        self.original = motif
        self.apply_changes = apply
        self.preview_background = ImageOps.contain(background, (540, 415), Image.Resampling.LANCZOS)
        self.proxy = ImageOps.contain(motif.image, (640, 640), Image.Resampling.LANCZOS)
        self.pending = self.drag = None
        body = ttk.Frame(self.window, padding=12)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nw", padx=(0, 10))
        self.placement = tk.StringVar(value=motif.placement)
        ttk.Label(left, text=tr("Placement")).grid(row=0, column=0, sticky="w")
        ttk.Combobox(left, textvariable=self.placement, values=PLACEMENTS, state="readonly",
                     width=13).grid(row=0, column=1, sticky="ew")
        self.fields = {}
        for row, (key, label, low, high) in enumerate(CONTROLS, 1):
            field = self.fields[key] = tk.StringVar(value=str(getattr(motif, key)))
            ttk.Label(left, text=tr(label)).grid(row=row, column=0, sticky="w", padx=(0,8), pady=3)
            widget = ttk.Spinbox(left, textvariable=field, from_=low, to=high, width=7)
            widget.grid(row=row, column=1, sticky="w")
            if key == "repeats":
                self.repeat_box = widget
            elif key == "rings":
                self.rings_box = widget
        row = len(CONTROLS)+1
        self.mandala_style = tk.StringVar(value=motif.mandala_style)
        self.treatment = tk.StringVar(value=motif.treatment)
        ttk.Label(left, text=tr("Mandala style")).grid(row=row, column=0, sticky="w", pady=3)
        self.style_box = ttk.Combobox(left, textvariable=self.mandala_style, values=MANDALA_STYLES,
                                      state="readonly", width=13)
        self.style_box.grid(row=row, column=1)
        ttk.Label(left, text="Image tones").grid(row=row+1, column=0, sticky="w", pady=3)
        ttk.Combobox(left, textvariable=self.treatment, values=TREATMENTS, state="readonly", width=13).grid(
            row=row+1, column=1)
        self.flip_x = tk.BooleanVar(value=motif.flip_x)
        self.flip_y = tk.BooleanVar(value=motif.flip_y)
        ttk.Checkbutton(left, text=tr("Flip left / right"), variable=self.flip_x).grid(row=row+2, columnspan=2, sticky="w")
        ttk.Checkbutton(left, text=tr("Flip up / down"), variable=self.flip_y).grid(row=row+3, columnspan=2, sticky="w")
        self.status = tk.StringVar()
        ttk.Label(left, textvariable=self.status, wraplength=240, justify="left").grid(
            row=row+4, columnspan=2, sticky="w", pady=6)
        width, height = self.preview_background.size
        self.canvas = tk.Canvas(body, width=max(260,width), height=max(340,height), background="#35424c",
                                highlightthickness=0, cursor="fleur")
        self.canvas.grid(row=0, column=1, sticky="n")
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.move)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        ttk.Label(body, text="Drag the preview to move the design. Positive Arch bends it upward; "
                  "negative bends it downward. An offset moves all copies together.",
                  wraplength=690).grid(row=1, columnspan=2, sticky="w", pady=6)
        buttons = ttk.Frame(body)
        buttons.grid(row=2, columnspan=2, sticky="ew")
        ttk.Button(buttons, text=tr("Center position"), command=self.center).pack(side="left")
        ttk.Button(buttons, text=tr("Reset edits"), command=self.reset).pack(side="left", padx=5)
        ttk.Button(buttons, text=tr("Cancel"), command=self.close).pack(side="right")
        self.apply_button = ttk.Button(buttons, text=tr("Apply design"), command=self.apply)
        self.apply_button.pack(side="right", padx=5)
        for variable in (self.placement, self.mandala_style, self.treatment, self.flip_x, self.flip_y, *self.fields.values()):
            variable.trace_add("write", self.refresh)
        self.window.grab_set()
        self.refresh()

    def settings(self):
        values = {}
        for key, label, low, high in CONTROLS:
            text = self.fields[key].get()
            try:
                value = int(text)
                if low <= value <= high:
                    values[key] = value
                    continue
            except ValueError:
                pass
            raise ValueError(f"{label} must be a whole number between {low} and {high}.")
        return replace(self.original, placement=self.placement.get(), flip_x=self.flip_x.get(),
                       flip_y=self.flip_y.get(), mandala_style=self.mandala_style.get(),
                       treatment=self.treatment.get(), **values)

    def refresh(self, *_):
        if self.pending is None:
            self.pending = self.window.after(35, self.redraw)

    def redraw(self):
        self.pending = None
        placement = self.placement.get()
        self.repeat_box.state(["!disabled" if placement in ("Ring", MANDALA) else "disabled"])
        for widget in (self.rings_box, self.style_box):
            widget.state(["!disabled" if placement == MANDALA else "disabled"])
        try:
            motif = replace(self.settings(), image=self.proxy)
            stamp, locations = motif_geometry(motif, self.preview_background.size)
            preview = compose_raster(self.preview_background, stamp, locations)
        except (ValueError, OSError) as error:
            self.status.set(str(error))
            self.apply_button.state(["disabled"])
            return
        self.photo = ImageTk.PhotoImage(preview)
        self.canvas.delete("all")
        self.canvas.create_image(int(self.canvas.cget("width"))//2, int(self.canvas.cget("height"))//2, image=self.photo)
        self.status.set("1 copy" if len(locations) == 1 else f"{len(locations)} copies")
        self.apply_button.state(["!disabled"])

    def press(self, event):
        try:
            settings = self.settings()
        except ValueError:
            return
        self.drag = event.x, event.y, settings.x, settings.y

    def move(self, event):
        if self.drag is not None:
            start_x, start_y, x, y = self.drag
            width, height = self.preview_background.size
            for name, value in (("x", x + (event.x-start_x)*100/width),
                                ("y", y + (event.y-start_y)*100/height)):
                self.fields[name].set(str(min(100, max(-100, round(value)))))

    def release(self, _event):
        self.drag = None

    def center(self):
        self.fields["x"].set("0")
        self.fields["y"].set("0")

    def reset(self):
        self.placement.set(self.original.placement)
        self.mandala_style.set(self.original.mandala_style)
        self.treatment.set(self.original.treatment)
        for key, variable in self.fields.items():
            variable.set(str(getattr(self.original, key)))
        self.flip_x.set(self.original.flip_x)
        self.flip_y.set(self.original.flip_y)

    def apply(self):
        try:
            settings = self.settings()
        except ValueError as error:
            self.status.set(str(error))
            return
        self.close()
        self.apply_changes(settings)

    def request_close(self):
        try:
            changed = self.settings() != self.original
        except ValueError:
            changed = True
        confirm_editor_close(self.window, changed, self.apply, self.close)

    def close(self):
        if self.pending is not None:
            self.window.after_cancel(self.pending)
        parent = self.window.master
        self.window.destroy()
        parent.grab_set()
