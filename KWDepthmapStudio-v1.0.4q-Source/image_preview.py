# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk


class PreviewPair:
    def __init__(self, parent, row, titles=("Source image", "Depth / image preview")):
        self.zoom = None
        self.center = (0.5, 0.5)
        self.button_zoom = tk.StringVar(value="Fit")
        self.controls = ttk.Frame(parent)
        self.controls.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        for text, action in (
            ("Fit", self.reset),
            ("100%", lambda: self.set_zoom(1.0)),
            ("−", lambda: self.step(1 / 1.25)),
            ("+", lambda: self.step(1.25)),
        ):
            ttk.Button(self.controls, text=text, command=action, width=5).pack(
                side="left", padx=(0, 4)
            )
        ttk.Label(self.controls, textvariable=self.button_zoom, width=13).pack(side="left")
        self.instructions = ttk.Label(self.controls, text="Mouse wheel to zoom · Drag to pan")
        self.instructions.pack(side="right")
        self.source = ImagePreview(parent, row - 1, 0, titles[0], self)
        self.depth = ImagePreview(parent, row - 1, 1, titles[1], self)

    def set_images(self, source):
        self.source.display(source)
        self.depth.display(None)
        self.reset()

    def reset(self):
        self.zoom = None
        self.center = (0.5, 0.5)
        self.refresh()

    def set_zoom(self, zoom):
        self.zoom = zoom
        self.refresh()

    def step(self, multiplier, pane=None, pointer=None):
        pane = pane or self.source
        if pane.image is None:
            pane = self.source
        if pane.image is None:
            return
        before = pane.scale()
        after = max(min(pane.fit_scale(), before), min(8.0, before * multiplier))
        if pointer:
            self.center = pane.pointer_center(pointer, before, after)
        self.set_zoom(after)

    def refresh(self):
        for pane in (self.source, self.depth):
            pane.schedule_render()

    def update_zoom_label(self):
        if self.source.image is None:
            self.button_zoom.set("Fit")
            return
        percentage = f"{self.source.scale():.0%}"
        self.button_zoom.set(f"Fit · {percentage}" if self.zoom is None else percentage)


class ImagePreview:
    def __init__(self, parent, row, column, title, pair):
        self.pair = pair
        self.image = self.photo = None
        self.pending = None
        self.drag = None
        self.transform = None
        frame = ttk.LabelFrame(parent, text=title, padding=4)
        frame.grid(row=row, column=column, sticky="nsew", padx=4, pady=(8, 0))
        self.canvas = tk.Canvas(frame, width=366, height=246, highlightthickness=0, borderwidth=0)
        self.canvas.pack(expand=True, fill="both")
        self.item = self.canvas.create_image(0, 0, anchor="nw")
        self.dimensions = ttk.Label(frame, text="—", anchor="center")
        self.dimensions.pack(fill="x", pady=(3, 0))
        self.canvas.bind("<Configure>", lambda _event: self.schedule_render())
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<ButtonPress-1>", self.begin_drag)
        self.canvas.bind("<B1-Motion>", self.pan)
        self.canvas.bind("<ButtonRelease-1>", self.end_drag)
        self.canvas.bind("<Double-Button-1>", lambda _event: self.pair.reset())

    def display(self, image):
        self.image = image
        self.dimensions.configure(text=f"{image.width:,} × {image.height:,} px" if image else "—")
        self.schedule_render()

    def viewport(self):
        return max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())

    def fit_scale(self):
        width, height = self.viewport()
        return min(1.0, width / self.image.width, height / self.image.height)

    def scale(self):
        return self.fit_scale() if self.pair.zoom is None else self.pair.zoom

    def center_at(self, scale, center):
        position = []
        for viewport, pixels, fraction in zip(self.viewport(), self.image.size, center):
            half = min(0.5, viewport / (2 * pixels * scale))
            position.append(max(half, min(1 - half, fraction)))
        return tuple(position)

    def pointer_center(self, pointer, before, after):
        old_center = self.center_at(before, self.pair.center)
        return tuple(
            fraction + (coordinate - viewport / 2) * (1 / before - 1 / after) / pixels
            for coordinate, viewport, pixels, fraction in zip(
                pointer, self.viewport(), self.image.size, old_center
            )
        )

    def wheel(self, event):
        self.pair.step(1.25 ** (event.delta / 120), self, (event.x, event.y))
        return "break"

    def begin_drag(self, event):
        if self.image is not None:
            self.drag = (event.x, event.y, self.center_at(self.scale(), self.pair.center))
            self.canvas.configure(cursor="fleur")

    def pan(self, event):
        if self.drag is None or self.image is None:
            return
        x, y, center = self.drag
        scale = self.scale()
        target = (
            center[0] - (event.x - x) / (self.image.width * scale),
            center[1] - (event.y - y) / (self.image.height * scale),
        )
        self.pair.center = self.center_at(scale, target)
        self.pair.refresh()

    def end_drag(self, _event):
        self.drag = None
        self.canvas.configure(cursor="")

    def schedule_render(self):
        if self.pending is None:
            self.pending = self.canvas.after_idle(self.render)

    def render_now(self):
        if self.pending is not None:
            self.canvas.after_cancel(self.pending)
        self.render()

    def render(self):
        self.pending = None
        if self is self.pair.source:
            self.pair.update_zoom_label()
        if self.image is None:
            self.transform = None
            self.canvas.itemconfigure(self.item, image="")
            self.photo = None
            return
        scale = self.scale()
        center = self.center_at(scale, self.pair.center)
        origin = []
        size = []
        box = []
        box_end = []
        for viewport, pixels, fraction in zip(self.viewport(), self.image.size, center):
            drawn = max(1, min(viewport, round(pixels * scale)))
            visible = min(pixels, drawn / scale)
            start = max(0, min(pixels - visible, fraction * pixels - visible / 2))
            origin.append((viewport - drawn) // 2)
            size.append(drawn)
            box.append(start)
            box_end.append(min(pixels, start + visible))
        frame = self.image.resize(tuple(size), Image.Resampling.BICUBIC, box=(*box, *box_end))
        self.transform = (origin, size, box, box_end)
        self.photo = ImageTk.PhotoImage(frame)
        self.canvas.coords(self.item, *origin)
        self.canvas.itemconfigure(self.item, image=self.photo)

    def image_point(self, x, y):
        if self.transform is None:
            return None
        origin, size, start, end = self.transform
        offset = (x - origin[0], y - origin[1])
        if any(not 0 <= coord < length for coord, length in zip(offset, size)):
            return None
        return tuple(int(low + coord * (high - low) / length)
                     for coord, length, low, high in zip(offset, size, start, end))
