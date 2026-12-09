# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

import tkinter as tk
from tkinter import messagebox, ttk

from depth_edits import BRUSHES, MASK_BRUSHES, Stroke, apply_edits, apply_stroke, masked_depth
from depth_output import render_image
from image_preview import PreviewPair
from window_view import fullscreen_button, theme_selector


class DepthEditWindow:
    def __init__(self, parent, depth, foreground, strokes, color, commit, open_depth_maps=None):
        self.depth, self.foreground = depth, foreground
        self.strokes, self.redo_strokes = list(strokes), []
        self.commit = commit
        self.applied_strokes = tuple(strokes)
        self.open_depth_maps = open_depth_maps
        self.points = None
        self.window = tk.Toplevel(parent)
        self.window.title(tr("Edit depth & mask"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        main = ttk.Frame(self.window, padding=12)
        main.grid(sticky="nsew")
        main.rowconfigure(0, weight=1)
        main.columnconfigure((0, 1), weight=1, uniform="preview")
        self.previews = PreviewPair(main, 1, ("Before edits", "After edits — paint here"))
        pane = self.previews.depth
        for preview in (self.previews.source, pane):
            preview.canvas.configure(background=color)
        pane.canvas.bind("<ButtonPress-1>", self.start_stroke)
        pane.canvas.bind("<B1-Motion>", self.extend_stroke)
        pane.canvas.bind("<ButtonRelease-1>", self.end_stroke)
        pane.canvas.unbind("<Double-Button-1>")
        pane.canvas.bind("<ButtonPress-3>", pane.begin_drag)
        pane.canvas.bind("<B3-Motion>", pane.pan)
        pane.canvas.bind("<ButtonRelease-3>", pane.end_drag)
        self.previews.instructions.configure(text="Wheel to zoom · Right-drag to pan · Paint on the right")
        self.previews.set_images(render_image(masked_depth(depth, foreground), "8-bit grayscale"))

        tools = ttk.Frame(main, padding=(0, 8))
        tools.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.brush = tk.StringVar(value=BRUSHES[0])
        self.radius = tk.IntVar(value=35)
        self.amount = tk.IntVar(value=35)
        self.feather = tk.DoubleVar(value=65)
        self.feather_amount = tk.StringVar(value="65%")
        ttk.Combobox(tools, textvariable=self.brush, values=BRUSHES, width=19,
                     state="readonly").pack(side="left", padx=(0, 8))
        for label, variable, maximum in (("Radius (px)", self.radius, 1000), ("Strength (%)", self.amount, 100)):
            ttk.Label(tools, text=tr(label)).pack(side="left", padx=(0, 4))
            ttk.Spinbox(tools, from_=1, to=maximum, textvariable=variable, width=5).pack(side="left", padx=(0, 8))
        ttk.Label(tools, text=tr("Feather")).pack(side="left", padx=(0, 4))
        feather = ttk.Scale(tools, from_=0, to=100, variable=self.feather, length=105,
                            command=lambda value: self.feather_amount.set(f"{round(float(value))}%"))
        feather.pack(side="left")
        ttk.Label(tools, textvariable=self.feather_amount, width=5).pack(side="left", padx=(4, 0))
        self.brush.trace_add("write", lambda *_: feather.state(
            ["disabled" if self.brush.get() in MASK_BRUSHES else "!disabled"]
        ))
        buttons = ttk.Frame(main)
        buttons.grid(row=3, column=0, columnspan=2, sticky="ew")
        ttk.Button(buttons, text=tr("Undo"), command=self.undo).pack(side="left")
        ttk.Button(buttons, text=tr("Redo"), command=self.redo).pack(side="left", padx=5)
        fullscreen_button(self.window, buttons).pack(side="left", padx=5)
        theme_selector(buttons)
        if open_depth_maps is not None:
            ttk.Button(buttons, text=tr("Back to Depth Maps"), command=lambda: self.close(return_to_depth=True)).pack(
                side="right"
            )
        else:
            ttk.Button(buttons, text=tr("Close"), command=self.close).pack(side="right")
        ttk.Button(buttons, text=tr("Apply edits"), command=self.apply).pack(side="right", padx=5)
        self.status = tk.StringVar()
        ttk.Label(main, textvariable=self.status).grid(row=4, column=0, columnspan=2, sticky="w", pady=(5, 0))
        self.window.bind("<Control-z>", lambda _event: self.undo())
        self.window.bind("<Control-y>", lambda _event: self.redo())
        self.replay()
        self.window.grab_set()

    def replay(self):
        self.edited_depth, self.edited_mask = apply_edits(self.depth, self.foreground, self.strokes)
        if not self.strokes:
            self.edited_depth = self.depth.copy()
            self.edited_mask = self.foreground.copy() if self.foreground is not None else None
        self.show_after()

    def show_after(self):
        image = render_image(masked_depth(self.edited_depth, self.edited_mask), "8-bit grayscale")
        self.previews.depth.display(image)
        state = "Unapplied edits" if tuple(self.strokes) != self.applied_strokes else "All edits applied"
        self.status.set(f"{len(self.strokes)} strokes · {state} · Paint on the right preview.")

    def start_stroke(self, event):
        point = self.previews.depth.image_point(event.x, event.y)
        if point is None:
            return
        try:
            radius, amount = self.radius.get(), self.amount.get()
            if not 1 <= radius <= 1000 or not 1 <= amount <= 100:
                raise ValueError
        except (tk.TclError, ValueError):
            self.status.set("Use a radius of 1–1000 pixels and a strength of 1–100%.")
            return
        self.stroke_settings = (self.brush.get(), radius, amount, round(float(self.feather.get())))
        self.points = [point]
        self.canvas_position = (event.x, event.y)

    def extend_stroke(self, event):
        if self.points is None:
            return
        pane = self.previews.depth
        point = pane.image_point(event.x, event.y)
        if point is not None and point != self.points[-1]:
            self.points.append(point)
            pane.canvas.create_line(*self.canvas_position, event.x, event.y, fill="#68bdff",
                                    width=max(2, self.stroke_settings[1] * 2 * pane.scale()),
                                    capstyle="round", tags="stroke")
            self.canvas_position = (event.x, event.y)

    def end_stroke(self, _event):
        if self.points is None:
            return
        brush, radius, amount, feather = self.stroke_settings
        stroke = Stroke(brush, radius, amount, tuple(self.points), feather)
        self.points = None
        self.previews.depth.canvas.delete("stroke")
        self.strokes.append(stroke)
        self.redo_strokes.clear()
        self.edited_mask = apply_stroke(self.edited_depth, self.edited_mask, stroke, self.depth)
        self.show_after()

    def undo(self):
        if self.strokes:
            self.redo_strokes.append(self.strokes.pop())
            self.replay()

    def redo(self):
        if self.redo_strokes:
            self.strokes.append(self.redo_strokes.pop())
            self.replay()

    def apply(self):
        strokes = tuple(self.strokes)
        if strokes != self.applied_strokes:
            self.commit(strokes)
            self.applied_strokes = strokes
        self.show_after()
        self.status.set(f"{len(strokes)} strokes applied to Depth Maps. Keep painting or return to Depth Maps.")

    def close(self, return_to_depth=False):
        if tuple(self.strokes) != self.applied_strokes:
            choice = messagebox.askyesnocancel(
                "Unapplied edits", "Apply the latest edits before leaving?", parent=self.window,
            )
            if choice is None:
                return
            if choice:
                self.apply()
        self.window.destroy()
        if return_to_depth:
            self.open_depth_maps()
