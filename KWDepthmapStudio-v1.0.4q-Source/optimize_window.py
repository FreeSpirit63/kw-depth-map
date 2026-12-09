# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np
from PIL import Image, ImageDraw

from depth_edits import apply_edits, masked_depth
from depth_optimize import adjust_surface, order_pins, refine_selection
from depth_output import render_image
from image_preview import PreviewPair
from window_view import ModelInstallCancelled


TOOLS = ("Refine selected area", "Near / far pins", "Shape & surface detail")


class OptimizeWindow:
    def __init__(self, parent, photo, depth, foreground, strokes, inverted, predict, commit, reset_depth):
        self.photo, self.before, self.candidate = photo, depth, None
        self.foreground, self.strokes = foreground, strokes
        self.before_edited, self.subject = apply_edits(depth, foreground, strokes)
        self.inverted, self.predict, self.commit = inverted, predict, commit
        self.reset_depth = reset_depth
        self.selection = np.zeros(depth.shape, np.uint8)
        self.pins = []
        self.last = self.disagreement = None
        self.busy = False
        self.results = Queue()
        self.window = tk.Toplevel(parent)
        self.window.title(tr("Optimize Depth Map"))
        self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        main = ttk.Frame(self.window, padding=10)
        main.grid(sticky="nsew")
        main.rowconfigure(0, weight=1)
        main.columnconfigure((0, 1), weight=1, uniform="view")
        self.pair = PreviewPair(main, 1, ("Source · select here", "Before  |  After"))
        self.pair.set_images(photo)
        pane = self.pair.source
        pane.canvas.bind("<ButtonPress-1>", self.press)
        pane.canvas.bind("<B1-Motion>", self.move)
        pane.canvas.bind("<ButtonRelease-1>", self.release)
        pane.canvas.unbind("<Double-Button-1>")
        pane.canvas.bind("<ButtonPress-3>", pane.begin_drag)
        pane.canvas.bind("<B3-Motion>", pane.pan)
        pane.canvas.bind("<ButtonRelease-3>", pane.end_drag)
        self.pair.instructions.configure(text="Select on the photo · Wheel to zoom · Right-drag to pan")
        tools = ttk.Frame(main)
        tools.grid(row=2, columnspan=2, sticky="w", pady=4)
        self.tool = tk.StringVar(value=TOOLS[0])
        picker = ttk.Combobox(tools, textvariable=self.tool, values=TOOLS, state="readonly", width=20)
        picker.pack(side="left", padx=(0, 6))
        self.radius = tk.StringVar(value="40")
        self.gap = tk.StringVar(value="12")
        self.shape = tk.StringVar(value="100")
        self.detail = tk.StringVar(value="70")
        def number(parent, label, var, low, high):
            ttk.Label(parent, text=tr(label)).pack(side="left", padx=(6, 2))
            ttk.Spinbox(parent, textvariable=var, from_=low, to=high, width=5).pack(side="left")
        number(tools, "Radius (px)", self.radius, 1, 1000)
        self.pin_options = ttk.Frame(tools)
        number(self.pin_options, "Min. depth gap (%)", self.gap, 1, 100)
        self.surface_options = ttk.Frame(tools)
        number(self.surface_options, "Shape (%)", self.shape, 0, 200)
        number(self.surface_options, "Detail (%)", self.detail, 0, 200)
        self.clear_button = ttk.Button(tools, text=tr("Clear selection / pins"), command=self.clear)
        self.clear_button.pack(side="right", padx=5)
        picker.bind("<<ComboboxSelected>>", self.change_tool)
        self.inputs = [picker, self.clear_button, *(child for frame in (tools, self.pin_options, self.surface_options)
                       for child in frame.winfo_children() if isinstance(child, ttk.Spinbox))]
        view = ttk.Frame(main)
        view.grid(row=3, columnspan=2, sticky="ew")
        self.shade = tk.BooleanVar(value=True)
        ttk.Checkbutton(view, text=tr("Shaded relief"), variable=self.shade, command=self.draw_result).pack(side="left")
        self.inspect = tk.BooleanVar()
        self.inspect_button = ttk.Checkbutton(view, text=tr("Highlight crop disagreement"), variable=self.inspect,
                                             command=self.draw_source)
        self.inspect_button.pack(side="left", padx=6)
        ttk.Label(view, text=tr("Before / After split")).pack(side="left")
        self.split = tk.DoubleVar(value=0)
        ttk.Scale(view, from_=0, to=100, variable=self.split, command=self.draw_split).pack(
            side="left", fill="x", expand=True, padx=5)
        buttons = ttk.Frame(main)
        buttons.grid(row=4, columnspan=2, sticky="ew", pady=5)
        ttk.Button(buttons, text=tr("Preview correction"), command=self.preview).pack(side="left")
        ttk.Button(buttons, text=tr("Reset all optimization"), command=self.reset).pack(side="left", padx=5)
        ttk.Button(buttons, text=tr("Cancel"), command=self.cancel).pack(side="right")
        self.apply_button = ttk.Button(buttons, text=tr("Apply preview"), command=self.apply)
        self.apply_button.pack(side="right", padx=5)
        self.status = tk.StringVar()
        ttk.Label(main, textvariable=self.status, wraplength=750).grid(row=5, columnspan=2, sticky="w")
        self.change_tool()
        self.draw_result()
        for variable in (self.radius, self.gap, self.shape, self.detail):
            variable.trace_add("write", lambda *_: self.invalidate())
        self.window.grab_set()

    def change_tool(self, _event=None):
        self.pin_options.pack_forget()
        self.surface_options.pack_forget()
        tool = self.tool.get()
        if tool == TOOLS[1]:
            self.pin_options.pack(side="left")
        if tool == TOOLS[2]:
            self.surface_options.pack(side="left")
        self.status.set("Click the nearer point, then the farther point." if tool == TOOLS[1]
                        else "Brush over the area on the photo, then choose Preview correction.")
        self.invalidate()

    def invalidate(self):
        if self.candidate is not None:
            self.candidate = None
            self.draw_result()
        self.disagreement = None
        self.inspect_button.state(["disabled"])
        self.apply_button.state(["disabled"])
        self.draw_source()

    def clear(self):
        if not self.busy:
            self.pins.clear()
            self.selection.fill(0)
            self.invalidate()

    @staticmethod
    def number(variable, low, high, label):
        try:
            value = int(variable.get())
            if low <= value <= high:
                return value
        except ValueError:
            pass
        raise ValueError(f"{label} must be a whole number from {low} to {high}.")

    def press(self, event):
        if self.busy:
            return
        pane = self.pair.source
        point = pane.image_point(event.x, event.y)
        if point is None:
            return
        if self.tool.get() == TOOLS[1]:
            if len(self.pins) == 2:
                self.pins.clear()
            self.pins.append(point)
            self.invalidate()
            self.status.set("Now click the farther point." if len(self.pins) == 1 else "Both pins placed. Preview the correction.")
            return
        try:
            self.paint_radius = self.number(self.radius, 1, 1000, "Radius")
        except ValueError as error:
            self.status.set(str(error))
            return
        self.last = point
        cv2.circle(self.selection, point, self.paint_radius, 255, -1)
        self.invalidate()

    def move(self, event):
        if self.last is None or self.busy:
            return
        pane = self.pair.source
        point = pane.image_point(event.x, event.y)
        if point is not None:
            cv2.line(self.selection, self.last, point, 255, self.paint_radius * 2)
            self.last = point
            r = max(1, self.paint_radius * pane.scale())
            pane.canvas.create_oval(event.x-r, event.y-r, event.x+r, event.y+r,
                                    outline="#61d6ff", tags="painting")

    def release(self, _event):
        if self.last is not None:
            self.last = None
            self.pair.source.canvas.delete("painting")
            self.draw_source()

    def draw_source(self):
        image = self.photo.copy()
        if self.tool.get() != TOOLS[1]:
            image.paste("#269ad1", mask=Image.fromarray(self.selection).point(lambda v: v//3))
        if self.inspect.get() and self.disagreement is not None:
            image.paste("#ff7033", mask=Image.fromarray(self.disagreement).point(lambda v: v//2))
        if self.tool.get() == TOOLS[1]:
            draw = ImageDraw.Draw(image)
            r = max(4, round(max(image.size)/110))
            for i, (x, y) in enumerate(self.pins):
                draw.ellipse((x-r, y-r, x+r, y+r), fill=("#38b75d", "#e86e34")[i], outline="white", width=2)
        self.pair.source.display(image)

    def draw_result(self):
        style = "Shaded relief" if self.shade.get() else "8-bit grayscale"
        self.left = render_image(masked_depth(self.before_edited, self.subject), style, self.subject)
        self.right = self.left
        if self.candidate is not None:
            edited, mask = apply_edits(self.candidate, self.foreground, self.strokes)
            self.right = render_image(masked_depth(edited, mask), style, mask)
        self.draw_split()

    def draw_split(self, _value=None):
        if not hasattr(self, "left"):
            return
        edge = round(self.photo.width * self.split.get()/100)
        if self.left is self.right or edge == 0:
            image = self.right
        elif edge == self.photo.width:
            image = self.left
        else:
            image = self.right.copy()
            image.paste(self.left.crop((0, 0, edge, image.height)), (0, 0))
            ImageDraw.Draw(image).line((edge, 0, edge, image.height), fill=170)
        self.pair.depth.display(image)

    def preview(self):
        if self.busy:
            return
        try:
            radius = self.number(self.radius, 1, 1000, "Radius")
            tool = self.tool.get()
            if tool == TOOLS[1]:
                if len(self.pins) != 2:
                    raise ValueError("Click the near and far points first.")
                gap = self.number(self.gap, 1, 100, "Depth gap") * 65535 / 100
                args = (*self.pins, radius, gap, self.inverted)
            elif tool == TOOLS[2]:
                args = (self.selection, radius, self.number(self.shape, 0, 200, "Shape")/100,
                        self.number(self.detail, 0, 200, "Detail")/100)
        except ValueError as error:
            self.status.set(str(error))
            return
        self.busy = True
        for widget in self.inputs:
            widget.state(["disabled"])
        self.apply_button.state(["disabled"])
        self.window.configure(cursor="watch")
        self.status.set("Preparing local preview…")
        def work():
            try:
                disagreement = None
                if tool == TOOLS[0]:
                    result, disagreement = refine_selection(self.photo, self.before, self.subject,
                        self.selection, radius, self.inverted, lambda crop: self.predict(crop, self.results.put))
                elif tool == TOOLS[1]:
                    result = order_pins(self.before, self.subject, *args)
                else:
                    result = adjust_surface(self.before, self.subject, *args)
                self.results.put(("done", (result, disagreement)))
            except ModelInstallCancelled:
                self.results.put(("error", "Model installation cancelled."))
            except Exception as error:
                self.results.put(("error", str(error) or type(error).__name__))
        Thread(target=work, daemon=True).start()
        self.window.after(50, self.check)

    def check(self):
        while True:
            try:
                event, data = self.results.get_nowait()
            except Empty:
                self.window.after(50, self.check)
                return
            if event == "install":
                data.show(self.window)
            elif event == "progress":
                self.status.set(data)
            else:
                self.busy = False
                for widget in self.inputs:
                    widget.state(["!disabled"])
                self.window.configure(cursor="")
                if event == "error":
                    self.invalidate()
                    self.status.set(data)
                else:
                    self.candidate, self.disagreement = data
                    self.ready()
                return

    def ready(self):
        self.apply_button.state(["!disabled"])
        self.inspect_button.state(["disabled" if self.disagreement is None else "!disabled"])
        self.draw_source()
        self.draw_result()
        self.status.set("Preview ready. Orange marks where the crop estimate differs from the current map by over 5% of the depth range."
                        if self.disagreement is not None else "Preview ready. Compare the split, then apply or cancel.")

    def reset(self):
        if not self.busy:
            self.candidate, self.disagreement = self.reset_depth, None
            self.ready()

    def apply(self):
        if self.candidate is not None and not self.busy:
            self.commit(self.candidate)
            self.window.destroy()

    def cancel(self):
        if not self.busy:
            self.window.destroy()
