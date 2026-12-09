# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr
from window_view import confirm_editor_close

from dataclasses import replace
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from artwork import compose_frame
from artwork_border import ArtFrame, BORDER_COLORS, BORDER_PLACEMENTS, BORDER_SHAPES, BORDER_STYLES
from color_picker import ColorPicker, color_value


class ArtFrameEditor:
    def __init__(self, parent, image, initial, on_apply):
        self.window = tk.Toplevel(parent)
        self.window.title(tr("Artwork Studio · Edit border"))
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.request_close)
        self.image = image
        self.initial = initial
        self.on_apply = on_apply
        self.pending = self.drag = self.handle = None
        self.viewport_scale = 1
        self.art_origin = (0, 0)

        self.window.rowconfigure(0, weight=1)
        self.window.columnconfigure(0, weight=1)
        main = ttk.Frame(self.window, padding=12)
        main.grid(sticky="nsew")
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)
        fields = ttk.Frame(main)
        fields.grid(row=0, column=0, sticky="nw", padx=(0, 12))
        self.fields = {}
        for row, (key, label, values) in enumerate((
            ("shape", "Shape", BORDER_SHAPES), ("style", "Style", BORDER_STYLES),
            ("placement", "Placement", BORDER_PLACEMENTS), ("color", "Color", None),
            ("width", "Thickness (px)", (1, 128)), ("scale", "Frame size (%)", (25, 200)),
            ("dx", "Move right (px)", (-2048, 2048)), ("dy", "Move down (px)", (-2048, 2048)),
        )):
            ttk.Label(fields, text=tr(label)).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
            variable = self.fields[key] = tk.StringVar(value=str(getattr(initial, key)))
            if key == "color":
                control = ColorPicker(fields, variable, BORDER_COLORS, label)
            elif isinstance(values[0], int):
                control = ttk.Spinbox(fields, textvariable=variable, from_=values[0], to=values[1], width=10)
                if key == "scale":
                    self.size_box = control
            else:
                control = ttk.Combobox(fields, textvariable=variable, values=values, width=17, state="readonly")
            control.grid(row=row, column=1, sticky="ew", pady=3)
        self.canvas = tk.Canvas(main, width=530, height=385, background="#424956", highlightthickness=0)
        self.canvas.grid(row=0, column=1, sticky="nsew")
        self.canvas.bind("<Configure>", self.schedule)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.move)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        ttk.Label(main, text="Drag the preview to move the frame. Drag the blue corner to resize it. "
                  "Outside frames grow as needed to keep the entire artwork clear.", wraplength=750).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=6)
        self.status = tk.StringVar()
        ttk.Label(main, textvariable=self.status).grid(row=2, column=0, columnspan=2, sticky="w")
        buttons = ttk.Frame(main)
        buttons.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(buttons, text=tr("Center border"), command=self.center).pack(side="left")
        ttk.Button(buttons, text=tr("Reset edits"), command=self.reset).pack(side="left", padx=5)
        ttk.Button(buttons, text=tr("Cancel"), command=self.close).pack(side="right")
        self.apply_button = ttk.Button(buttons, text=tr("Apply border"), command=self.apply)
        self.apply_button.pack(side="right", padx=5)
        for variable in self.fields.values():
            variable.trace_add("write", self.schedule)
        self.window.grab_set()
        self.schedule()

    def settings(self):
        values = {key: var.get() for key, var in self.fields.items()}
        try:
            for key in ("width", "scale", "dx", "dy"):
                values[key] = int(values[key])
        except ValueError:
            raise ValueError("Enter whole numbers for thickness, size and movement.") from None
        values["color"] = color_value(values["color"], BORDER_COLORS)
        return ArtFrame(**values)

    def schedule(self, *_):
        if not self.pending:
            self.pending = self.window.after(35, self.draw)

    def draw(self):
        self.pending = None
        self.size_box.configure(from_=100 if self.fields["placement"].get() == "Outside frame" else 25)
        try:
            frame = self.settings()
            geo = frame.geometry(self.image.size)
        except ValueError as error:
            self.status.set(str(error))
            self.handle = None
            self.apply_button.state(["disabled"])
            return
        self.apply_button.state(["!disabled"])
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(cw, ch) < 20:
            return
        ratio = self.drag[4] if self.drag else min((cw-24)/geo.canvas[0], (ch-24)/geo.canvas[1], 900/max(geo.canvas))
        ratio = min(ratio, 1800/max(geo.canvas))
        self.viewport_scale = ratio
        proxy = geo.scaled(ratio)
        source = self.image.resize(tuple(max(1, round(e * ratio)) for e in self.image.size),
                                   Image.Resampling.LANCZOS)
        small_frame = replace(frame, width=max(1, min(128, round(frame.width*ratio), min(proxy.frame)-1)))
        preview, _ = compose_frame(source, None, small_frame, proxy)
        self.photo = ImageTk.PhotoImage(preview)
        if self.drag:
            origin = self.drag[-1]
            x, y = origin[0] - proxy.image_xy[0], origin[1] - proxy.image_xy[1]
        else:
            x, y = (cw-preview.width)//2, (ch-preview.height)//2
        self.art_origin = (x + proxy.image_xy[0], y + proxy.image_xy[1])
        self.canvas.delete("all")
        self.canvas.create_image(x, y, anchor="nw", image=self.photo)
        self.handle = None
        if frame.shape != "None":
            left, top = x+proxy.frame_xy[0], y+proxy.frame_xy[1]
            right, bottom = left+proxy.frame[0], top+proxy.frame[1]
            self.canvas.create_rectangle(left, top, right, bottom, outline="#96ccff", dash=(3, 4))
            self.handle = (right, bottom)
            self.canvas.create_rectangle(right-6, bottom-6, right+6, bottom+6, fill="#4599cf", outline="white")
        self.status.set(f"Frame: {geo.frame[0]:,} × {geo.frame[1]:,} px  ·  Output: "
                        f"{geo.canvas[0]:,} × {geo.canvas[1]:,} px")

    def press(self, event):
        if self.handle is None:
            return
        try:
            frame = self.settings()
        except ValueError:
            return
        resize = max(abs(event.x-self.handle[0]), abs(event.y-self.handle[1])) <= 9
        geo = frame.geometry(self.image.size)
        self.drag = (event.x, event.y, frame, geo.frame, self.viewport_scale, resize, self.art_origin)

    def move(self, event):
        if self.drag is None:
            return
        x, y, frame, (width, height), ratio, resize, _ = self.drag
        dx, dy = (event.x-x)/ratio, (event.y-y)/ratio
        if resize:
            fraction = 2 * (dx * width + dy * height) / (width**2 + height**2)
            minimum = 100 if frame.placement == "Outside frame" else 25
            value = min(200, max(minimum, round(frame.scale*(1+fraction))))
            self.fields["scale"].set(str(value))
        else:
            for key, value in (("dx", frame.dx+dx), ("dy", frame.dy+dy)):
                self.fields[key].set(str(min(2048, max(-2048, round(value)))))

    def release(self, _):
        self.drag = None
        self.schedule()

    def center(self):
        self.fields["dx"].set("0")
        self.fields["dy"].set("0")

    def reset(self):
        for key, var in self.fields.items():
            var.set(str(getattr(self.initial, key)))

    def apply(self):
        try:
            frame = self.settings()
            frame.geometry(self.image.size)
        except ValueError as error:
            messagebox.showinfo("Edit border", str(error), parent=self.window)
            return
        self.close()
        self.on_apply(frame)

    def request_close(self):
        changed = any(var.get() != str(getattr(self.initial, key)) for key, var in self.fields.items())
        confirm_editor_close(self.window, changed, self.apply, self.close)

    def close(self):
        if self.pending:
            self.window.after_cancel(self.pending)
        parent = self.window.master
        self.window.destroy()
        parent.grab_set()
