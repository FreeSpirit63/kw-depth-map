# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np
from PIL import Image, ImageTk


class ReliefInspector:
    def __init__(self, parent, background):
        self.mesh = None
        self.frame = ttk.Frame(parent, padding=6)
        self.canvas = tk.Canvas(self.frame, background=background, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw())
        tools = ttk.Frame(self.frame)
        tools.pack(fill="x")
        self.position = tk.DoubleVar(value=50)
        self.limit = tk.StringVar(value="1.0")
        ttk.Label(tools, text=tr("Section position")).pack(side="left")
        ttk.Scale(tools, from_=0, to=100, variable=self.position,
                  command=lambda _value: self.draw()).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Label(tools, text=tr("Flag thickness below (mm)")).pack(side="left", padx=(12, 4))
        threshold = ttk.Spinbox(tools, from_=0, to=40, textvariable=self.limit, width=5, increment=0.1)
        threshold.pack(side="left")
        self.limit.trace_add("write", lambda *_args: self.draw())
        self.status = tk.StringVar(value="Build a relief to inspect its thickness and cross-section.")
        ttk.Label(self.frame, textvariable=self.status, wraplength=650).pack(anchor="w", pady=(5, 0))

    def show(self, mesh):
        self.mesh = mesh
        self.count, self.labels = cv2.connectedComponents(mesh.cells.astype(np.uint8), connectivity=4)
        active = np.zeros_like(mesh.heights, dtype=bool)
        for corners in (active[:-1, :-1], active[1:, :-1], active[:-1, 1:], active[1:, 1:]):
            corners |= mesh.cells
        used = mesh.heights[active]
        self.low, self.high = float(used.min()), float(used.max())
        self.cell_low = np.minimum.reduce((
            mesh.heights[:-1, :-1], mesh.heights[1:, :-1],
            mesh.heights[:-1, 1:], mesh.heights[1:, 1:],
        ))
        self.draw()

    def draw(self):
        if self.mesh is None:
            return
        try:
            threshold = float(self.limit.get())
        except ValueError:
            return
        if not 0 <= threshold <= 40:
            return
        self.canvas.delete("all")
        mesh = self.mesh
        ny, nx = mesh.cells.shape
        row = min(ny - 1, round((ny - 1) * self.position.get() / 100))
        thin = (self.cell_low < threshold) & mesh.cells
        islands = self.count - 1
        self.status.set(
            f"Thickness: {self.low:.2f}–{self.high:.2f} mm · Separate islands: {islands} · "
            f"{np.count_nonzero(thin):,} cells below {threshold:g} mm (red)."
        )
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width <= 50 or height <= 50:
            return
        swatches = np.array([
            (77, 143, 202), (104, 177, 128), (157, 113, 198), (207, 149, 84),
        ], dtype=np.uint8)
        plan = swatches[(self.labels - 1) % len(swatches)].copy()
        plan[~mesh.cells] = (31, 40, 55)
        plan[thin] = (242, 75, 79)
        plan_width = max(1, width // 3 - 25)
        plan_height = max(1, height - 45)
        scale = min(plan_width / mesh.width, plan_height / mesh.height)
        plan_size = (max(1, round(mesh.width * scale)), max(1, round(mesh.height * scale)))
        image = Image.fromarray(plan).resize(plan_size, Image.Resampling.NEAREST)
        self.photo = ImageTk.PhotoImage(image)
        plan_x, plan_y = 10, 26
        self.canvas.create_image(plan_x, plan_y, anchor="nw", image=self.photo)
        self.canvas.create_text(plan_x, 12, anchor="w", text=tr("Thickness map"), fill="#6b8cb0")
        line_y = plan_y + plan_size[1] * (row + 0.5) / ny
        self.canvas.create_line(plan_x, line_y, plan_x + plan_size[0], line_y, fill="#fff478")

        left, right = width // 3 + 6, width - 14
        baseline, ceiling = height - 22, 32
        self.canvas.create_text(left, 12, anchor="w", text=tr("Cross-section (height enlarged)"), fill="#6b8cb0")
        self.canvas.create_line(left, baseline, right, baseline, fill="#6b8cb0")
        top = (mesh.heights[row] + mesh.heights[row + 1]) * 0.5
        diagonal = (mesh.heights[row, 1:] + mesh.heights[row + 1, :-1]) * 0.5
        px = np.linspace(left, right, nx + 1)
        py = baseline - (baseline - ceiling) * top / self.high
        middle = baseline - (baseline - ceiling) * diagonal / self.high
        for column in np.flatnonzero(mesh.cells[row]):
            color = "#f24b4f" if thin[row, column] else "#4d8fca"
            self.canvas.create_polygon(px[column], baseline, px[column], py[column],
                                       (px[column] + px[column + 1]) / 2, middle[column],
                                       px[column + 1], py[column + 1], px[column + 1], baseline,
                                       fill=color, outline=color)
        backing = baseline - (baseline - ceiling) * mesh.base / self.high
        self.canvas.create_line(left, backing, right, backing, fill="#9eaec0", dash=(3, 3))
