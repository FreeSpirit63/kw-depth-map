# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from collections import Counter
from io import BytesIO
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageTk

from artwork import compose_frame
from artwork_border import cutout_mask, perimeter
from bas_relief import PROFILES, profile_weight


def artwork_masks(art):
    """Use visible SVG fills as group IDs, never as luminance/height."""
    base = art.unframed or art
    vector = ET.fromstring(base.svg) if base.svg else None
    fills = Counter()
    if vector is not None:
        fills.update(node.get("fill") for node in vector.iter() if node.get("fill") not in (None, "none"))
    names = ["Frame"] if art.frame else []
    names.extend(f"Vector fill {fill}" for fill, _ in fills.most_common())
    if not fills:
        names.append("Artwork silhouette")

    def mask(name):
        if name == "Frame":
            blank = Image.new("RGBA", base.image.size)
            return compose_frame(blank, None, art.frame)[0].getchannel("A")
        if name == "Artwork silhouette":
            source = base.image.convert("RGBA").getchannel("A")
        else:
            import resvg_py
            drawing = ET.fromstring(base.svg)
            selected = name.removeprefix("Vector fill ")
            for element in drawing.iter():
                fill = element.get("fill")
                if fill and fill != "none":
                    element.set("fill", "white" if fill == selected else "black")
            encoded = resvg_py.svg_to_bytes(svg_string=ET.tostring(drawing, encoding="unicode"))
            with Image.open(BytesIO(encoded)) as raster:
                rgba = raster.convert("RGBA")
                source = ImageChops.multiply(rgba.getchannel("R"), rgba.getchannel("A"))
        if art.frame is None:
            return source
        geo = art.frame.geometry(base.image.size)
        result = Image.new("L", geo.canvas)
        result.paste(source, geo.image_xy)
        if art.frame.placement == "Shape cutout":
            outline = perimeter(art.frame.shape, geo.frame, 0) + geo.frame_xy
            clip = cutout_mask(Image.new("RGBA", geo.canvas, "white"), outline).getchannel("A")
            result = ImageChops.multiply(result, clip)
        return result
    return names, mask


def height_map(size, mask_for, layers, longest_mm, bevel_mm):
    peak = max(height for height, _ in layers.values())
    if not 0 < peak <= 20:
        raise ValueError("Give at least one visible layer a height above zero (up to 20 mm).")
    edge_px = bevel_mm * max(size) / longest_mm
    depth = np.zeros(size[::-1], np.uint16)
    for name, (height, profile) in layers.items():
        if not height:
            continue
        coverage = np.asarray(mask_for(name).convert("L"))
        if coverage.shape != depth.shape:
            raise ValueError(f"The {name} layer does not match the artwork dimensions.")
        weight = profile_weight(coverage, profile, edge_px)
        np.maximum(depth, np.rint(weight * (height / peak * 65535)).astype(np.uint16), out=depth)
    if not depth.any():
        raise ValueError("The selected layers contain no raised pixels at these settings.")
    return depth, peak


def detail_overlay(image, layer, diameter_px):
    """Disk opening on ridges and gaps; distance transforms avoid huge tool kernels."""
    inside = np.asarray(layer.convert("L")) >= 128
    output = np.array(image.convert("RGB"))
    for field, color in ((inside, (255, 82, 48)), (~inside, (55, 160, 255))):
        padded = np.pad(field.astype(np.uint8), 1, mode="edge")
        distance = cv2.distanceTransform(padded, cv2.DIST_L2, 5)[1:-1, 1:-1]
        centers = field & (distance >= (diameter_px + 1)/2)
        if centers.any():
            to_center = cv2.distanceTransform((~centers).astype(np.uint8), cv2.DIST_L2, 5)
            narrow = field & (to_center > diameter_px / 2)
        else:
            narrow = field
        output[narrow] = color
    return Image.fromarray(output)


class LayerReliefWindow:
    def __init__(self, parent, size, names, mask_for, artwork, folder):
        self.window = tk.Toplevel(parent)
        self.window.title(tr("Raised artwork layers"))
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.size, self.artwork, self.mask_for = size, artwork, mask_for
        self.folder = Path(folder)
        self.results = Queue()
        self.busy = False
        self.image = None
        self.layers = {name: (0., "Flat") for name in names}
        self.layers[names[0]] = (.8, "Beveled")
        self.active = names[0]
        main = ttk.Frame(self.window, padding=12)
        main.pack(fill="both", expand=True)
        ttk.Label(main, wraplength=560, text="Set absolute heights above the backing. Zero skips a layer; "
                  "overlapping layers use the taller height. The edge width is measured at the finished size.").pack(anchor="w")
        self.list = ttk.Treeview(main, columns=("height", "profile"), selectmode="browse", height=7)
        self.list.heading("#0", text=tr("Layer"))
        self.list.heading("height", text=tr("Height (mm)"))
        self.list.heading("profile", text=tr("Edge profile"))
        self.list.column("height", width=90)
        self.list.column("profile", width=100)
        for name, values in self.layers.items():
            self.list.insert("", "end", iid=name, text=name, values=values)
        scrollbar = ttk.Scrollbar(main, command=self.list.yview)
        self.list.configure(yscrollcommand=scrollbar.set)
        row = ttk.Frame(main)
        row.pack(fill="x", pady=5)
        self.list.pack(in_=row, side="left", fill="both", expand=True)
        scrollbar.pack(in_=row, side="right", fill="y")
        self.height = tk.StringVar(value="0.8")
        self.profile = tk.StringVar(value="Beveled")
        self.longest = tk.StringVar(value="75")
        self.bevel = tk.StringVar(value="0.3")
        self.tool = tk.StringVar(value="0.2")
        self.controls = []
        def number(parent, name, variable, low, high, step):
            ttk.Label(parent, text=name).pack(side="left", padx=(5, 2))
            widget = ttk.Spinbox(parent, textvariable=variable, from_=low, to=high, increment=step, width=6)
            widget.pack(side="left")
            self.controls.append(widget)
        row = ttk.Frame(main)
        row.pack(anchor="w")
        number(row, "Layer height (mm)", self.height, 0, 20, .1)
        profile = ttk.Combobox(row, textvariable=self.profile, values=PROFILES, state="readonly", width=9)
        profile.pack(side="left", padx=4)
        self.controls.append(profile)
        number(row, "Edge width (mm)", self.bevel, .01, 20, .05)
        row = ttk.Frame(main)
        row.pack(anchor="w", pady=6)
        number(row, "Longest side (mm)", self.longest, 1, 100, 1)
        number(row, "Spot / cutter diameter (mm)", self.tool, .01, 20, .05)
        buttons = ttk.Frame(main)
        buttons.pack(fill="x")
        for label, kind in (("Check selected layer at size", "check"), ("Build relief / STL…", "build")):
            button = ttk.Button(buttons, text=tr(label), command=lambda kind=kind: self.start(kind))
            button.pack(side="left", padx=3)
            self.controls.append(button)
        self.preview = ttk.Label(main, anchor="center")
        self.preview.pack(fill="x")
        self.status = tk.StringVar(value="Select a layer to change its height and profile.")
        ttk.Label(main, textvariable=self.status, wraplength=560).pack(anchor="w", pady=4)
        self.list.selection_set(names[0])
        self.list.bind("<<TreeviewSelect>>", self.select)
        for variable in (self.height, self.profile):
            variable.trace_add("write", self.store)
        self.window.grab_set()

    def store(self, *_):
        if self.active:
            values = self.height.get(), self.profile.get()
            self.layers[self.active] = values
            self.list.item(self.active, values=values)

    def select(self, _event):
        selected = self.list.selection()
        if selected and not self.busy:
            name = selected[0]
            self.active = None
            height, profile = self.layers[name]
            self.height.set(str(height))
            self.profile.set(profile)
            self.active = name

    def start(self, kind):
        if self.busy:
            return
        try:
            longest, bevel = float(self.longest.get()), float(self.bevel.get())
            if not 1 <= longest <= 100 or not .01 <= bevel <= 20:
                raise ValueError("Use a longest side of 1–100 mm and an edge width of 0.01–20 mm.")
            layers = {name: (float(height), profile) for name, (height, profile) in self.layers.items()}
            if any(not 0 <= height <= 20 for height, _ in layers.values()):
                raise ValueError("Layer heights must be between 0 and 20 mm.")
            diameter = float(self.tool.get()) if kind == "check" else .2
            if not .01 <= diameter <= 20:
                raise ValueError("Use a tool diameter of 0.01–20 mm.")
        except ValueError as error:
            self.status.set(str(error))
            return
        self.busy = True
        for widget in self.controls:
            widget.state(["disabled"])
        self.list.state(["disabled"])
        self.status.set("Rendering artwork layers…")
        name = self.active
        def work():
            try:
                if self.image is None:
                    self.image = self.artwork()
                if kind == "build":
                    depth, peak = height_map(self.size, self.mask_for, layers, longest, bevel)
                    self.results.put(("build", (depth, peak, longest)))
                else:
                    overlay = detail_overlay(self.image, self.mask_for(name), diameter * max(self.size)/longest)
                    overlay.thumbnail((560, 310), Image.Resampling.LANCZOS)
                    self.results.put(("check", overlay))
            except Exception as error:
                self.results.put(("error", str(error) or type(error).__name__))
        Thread(target=work, daemon=True).start()
        self.window.after(50, self.finish)

    def finish(self):
        try:
            event, value = self.results.get_nowait()
        except Empty:
            self.window.after(50, self.finish)
            return
        self.busy = False
        for widget in self.controls:
            widget.state(["!disabled"])
        self.list.state(["!disabled"])
        self.select(None)
        if event == "error":
            self.status.set(value)
        elif event == "check":
            self.photo = ImageTk.PhotoImage(value)
            self.preview.configure(image=self.photo)
            self.status.set("Orange: narrow raised detail. Blue: narrow gaps. This geometric check is an estimate.")
        else:
            from relief_window import ReliefWindow
            depth, peak, longest = value
            mask = np.asarray(self.image.convert("RGBA").getchannel("A")).copy()
            relief = ReliefWindow(self.window, self.folder / "layered-artwork.png", self.image.convert("RGB"), depth,
                                  mask, lambda: mask, self.folder, "#303641",
                                  {"height": peak, "size": longest, "quality": "Fine detail"}, layered=True)
            relief.window.bind("<Destroy>", lambda e: self.window.grab_set() if e.widget is relief.window else None)
            self.status.set("Relief ready. Its initial dimensions preserve your layer heights.")

    def close(self):
        if not self.busy:
            parent = self.window.master
            self.window.destroy()
            parent.grab_set()
