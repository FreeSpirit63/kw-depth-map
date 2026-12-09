# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

import math
import tkinter as tk
from tkinter import ttk

import numpy as np
from PIL import Image, ImageTk

from relief_render import render_surface, surface_normals


HOME_YAW, HOME_PITCH = -.44, .63
SPEEDS = {"Precise": .45, "Normal": 1.0, "Fast": 1.6}


def view_axes(yaw, pitch):
    cosine, sine = math.cos(yaw), math.sin(yaw)
    tilt, slope = math.cos(pitch), math.sin(pitch)
    return np.array([
        [cosine, -sine, 0],
        [sine * tilt, cosine * tilt, -slope],
        [sine * slope, cosine * slope, tilt],
    ], dtype=np.float32)


class ReliefViewer:
    def __init__(self, parent, background):
        self.frame = ttk.Frame(parent, padding=6)
        self.canvas = tk.Canvas(self.frame, background=background, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        toolbar = ttk.Frame(self.frame)
        toolbar.pack(fill="x", pady=(4, 0))
        ttk.Label(toolbar, text="Drag the on-view handles · Scroll to zoom").pack(side="left")
        ttk.Button(toolbar, text=tr("Reset view"), command=self.reset).pack(side="right")
        self.exaggerate = tk.BooleanVar(value=True)
        ttk.Checkbutton(toolbar, text=tr("Boost height in preview"), variable=self.exaggerate,
                        command=self.schedule).pack(side="right", padx=5)
        self.appearance = tk.StringVar(value="Relief shading")
        appearance = ttk.Combobox(toolbar, textvariable=self.appearance, width=14, state="readonly",
                                  values=("Relief shading", "Height colors", "Wireframe"))
        appearance.pack(side="right", padx=5)
        appearance.bind("<<ComboboxSelected>>", lambda _event: self.schedule())
        navigation = ttk.Frame(self.frame)
        navigation.pack(fill="x", pady=(4, 0))
        self.mode = tk.StringVar(value="Rotate")
        for mode in ("Rotate", "Move"):
            ttk.Radiobutton(navigation, text=mode, value=mode, variable=self.mode).pack(
                side="left", padx=(0, 6)
            )
        ttk.Label(navigation, text="Move relief:").pack(side="left", padx=(8, 4))
        for label, dx, dy in (("←", -1, 0), ("↑", 0, -1), ("↓", 0, 1), ("→", 1, 0)):
            ttk.Button(navigation, text=tr(label), width=3,
                       command=lambda dx=dx, dy=dy: self.nudge(dx, dy)).pack(side="left", padx=2)
        self.speed = tk.StringVar(value="Precise")
        ttk.Label(navigation, text=tr("Speed:")).pack(side="left", padx=(12, 4))
        ttk.Combobox(navigation, textvariable=self.speed, values=tuple(SPEEDS),
                     width=8, state="readonly").pack(side="left")
        self.handles = tk.BooleanVar(value=True)
        ttk.Checkbutton(navigation, text=tr("On-view handles"), variable=self.handles,
                        command=self.draw_handles).pack(side="right")
        self.mesh = None
        self.drag = None
        self.pending = None
        self.settle = None
        self.rendered_pan = (0, 0)
        self.frame_item = self.canvas.create_image(0, 0, anchor="nw", tags="mesh")
        self.canvas.bind("<Configure>", lambda _event: self.schedule())
        self.canvas.bind("<Map>", lambda _event: self.schedule())
        self.canvas.bind("<<StudioThemeChanged>>", lambda _event: self.schedule())
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<ButtonPress-3>", lambda event: self.press(event, "Move"))
        self.canvas.bind("<B3-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-3>", self.release)
        self.canvas.bind("<Unmap>", self.release)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Motion>", self.hover_handle)
        self.reset()

    def show(self, mesh, color):
        triangles = mesh.triangles()
        bounds = np.ptp(triangles.reshape(-1, 3), axis=0)
        self.relief_height = max(0.01, bounds[2] - mesh.base)
        self.boost = max(1.0, min(30.0, max(bounds[:2]) * 0.17 / self.relief_height))
        self.color = np.asarray(color)
        self.mesh = mesh
        self.geometry_boost = None
        self.reset()

    def reset(self):
        self.yaw, self.pitch, self.zoom = HOME_YAW, HOME_PITCH, 1.0
        self.pan = (0, 0)
        self.schedule()

    def set_color(self, color):
        self.color = np.asarray(color)
        self.schedule()

    def press(self, event, mode=None):
        if self.mesh is None:
            return
        mode = mode or self.handle_at(event.x, event.y) or self.mode.get()
        self.drag = (event.x, event.y, mode)
        self.canvas.configure(cursor=self.cursor_for(mode))

    def handle_at(self, x, y):
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):
            for tag in self.canvas.gettags(item):
                if tag.startswith("handle:"):
                    return tag.partition(":")[2]
        return None

    @staticmethod
    def cursor_for(mode):
        return {"Move": "fleur", "Horizontal": "sb_h_double_arrow", "Vertical": "sb_v_double_arrow",
                "Rotate": "hand2", "Zoom": "sizing"}.get(mode, "")

    def hover_handle(self, event):
        if self.drag is None:
            self.canvas.configure(cursor=self.cursor_for(self.handle_at(event.x, event.y)))

    def draw_handles(self):
        self.canvas.delete("view-handles")
        if self.mesh is None or not self.handles.get():
            return
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width < 210 or height < 52:
            return
        start, y = width - 200, height - 40
        for index, (mode, label) in enumerate((
            ("Horizontal", "↔ X"), ("Vertical", "↕ Y"), ("Rotate", "Rotate"), ("Zoom", "Zoom"),
        )):
            x = start + index * 48
            tags = ("view-handles", f"handle:{mode}")
            self.canvas.create_rectangle(x, y, x + 44, y + 28, fill="#23344a", outline="#7297c4", tags=tags)
            self.canvas.create_text(x + 22, y + 14, text=tr(label), fill="#ffffff", tags=tags)

    def motion(self, event):
        if self.drag is None:
            return
        x, y, mode = self.drag
        dx, dy = event.x - x, event.y - y
        self.drag = (event.x, event.y, mode)
        speed = SPEEDS[self.speed.get()]
        if mode in ("Move", "Horizontal", "Vertical"):
            self.move(0 if mode == "Vertical" else dx * speed, 0 if mode == "Horizontal" else dy * speed)
        elif mode == "Zoom":
            self.zoom = max(.3, min(5.0, self.zoom * math.exp(max(-3, min(3, -dy * .008 * speed)))))
            self.schedule()
        else:
            self.yaw += dx * .012 * speed
            self.pitch += dy * .012 * speed
            self.schedule()

    def release(self, _event):
        if self.drag is not None:
            self.drag = None
            self.canvas.configure(cursor="")
            self.schedule()

    def move(self, dx, dy):
        x, y = self.pan
        self.pan = (x + dx, y + dy)
        self.canvas.coords(self.frame_item, self.pan[0] - self.rendered_pan[0],
                           self.pan[1] - self.rendered_pan[1])

    def nudge(self, dx, dy):
        if self.mesh is not None:
            distance = max(3, round(min(self.canvas.winfo_width(), self.canvas.winfo_height())
                                    * .035 * SPEEDS[self.speed.get()]))
            self.move(dx * distance, dy * distance)
            self.finish_motion_later()

    def wheel(self, event):
        if self.mesh is None:
            return "break"
        self.zoom = max(.3, min(5.0, self.zoom * 1.18 ** (event.delta / 120 * SPEEDS[self.speed.get()])))
        self.finish_motion_later()
        self.schedule()
        return "break"

    def finish_motion_later(self):
        if self.settle is not None:
            self.canvas.after_cancel(self.settle)
        self.settle = self.canvas.after(140, self.finish_motion)

    def finish_motion(self):
        self.settle = None
        self.schedule()

    def schedule(self):
        if self.pending is None:
            self.pending = self.canvas.after(25, self.draw)

    def draw(self):
        self.pending = None
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        self.canvas.delete("placeholder")
        if self.mesh is None:
            self.canvas.create_text(width / 2, height / 2, text=tr("Build a relief to see it here."),
                                    fill="#748ba8", tags="placeholder")
            return
        axes = view_axes(self.yaw, self.pitch)
        mesh = self.mesh
        boost = self.boost if self.exaggerate.get() else 1
        if self.geometry_boost != boost:
            self.vertices = mesh.vertices.copy()
            z = self.vertices[:, 2]
            z += np.maximum(0, z - mesh.base) * (boost - 1)
            self.face_normals, self.normals = surface_normals(
                self.vertices, mesh.faces, np.count_nonzero(mesh.cells) * 2, mesh.heights.size,
            )
            used = self.vertices[np.unique(mesh.faces)]
            self.pivot = (used.min(axis=0) + used.max(axis=0)) / 2
            self.fit_span = np.maximum(np.ptp(used @ view_axes(HOME_YAW, HOME_PITCH).T, axis=0), .001)
            self.geometry_boost = boost
        visible = (self.face_normals @ axes[2]) > 0
        projected = ((self.vertices - self.pivot) @ axes.T)[mesh.faces[visible]]
        if not len(projected):
            return
        moving = self.drag is not None or self.settle is not None
        frame_scale = min(1, (440 if moving else 1700) / max(width, height))
        frame_size = (max(1, round(width * frame_scale)), max(1, round(height * frame_scale)))
        scale = .82 * min(frame_size[0] / self.fit_span[0], frame_size[1] / self.fit_span[1]) * self.zoom
        projected[:, :, :2] *= (scale, -scale)
        projected[:, :, :2] += np.asarray(frame_size) / 2 + np.asarray(self.pan) * frame_scale
        heights = (mesh.vertices[mesh.faces[visible], 2] - mesh.base) / self.relief_height
        background = tuple(channel // 257 for channel in self.canvas.winfo_rgb(self.canvas.cget("background")))
        frame = render_surface(projected, self.normals[visible] @ axes.T, heights, frame_size,
                               self.color, background, self.appearance.get())
        image = Image.fromarray(frame)
        if frame_size != (width, height):
            image = image.resize((width, height), Image.Resampling.BILINEAR)
        photo = ImageTk.PhotoImage(image)
        self.canvas.coords(self.frame_item, 0, 0)
        self.canvas.itemconfigure(self.frame_item, image=photo)
        self.photo = photo
        self.rendered_pan = self.pan
        self.draw_handles()
