# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
import numpy as np
from PIL import Image

from depth_models import MODELS
from depth_output import render_image
from image_preview import PreviewPair
from window_view import ModelInstallCancelled, fullscreen_button, theme_selector


class ModelCompareWindow:
    def __init__(self, parent, primary, other_prediction, color, model_name, foreground):
        self.primary, self.foreground = primary, foreground
        self.other_prediction = other_prediction
        self.busy = False
        self.other = self.disagreement = None
        self.results = Queue()
        self.window = tk.Toplevel(parent)
        self.window.title(tr("Compare depth models"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        main = ttk.Frame(self.window, padding=12)
        main.grid(sticky="nsew")
        main.columnconfigure((0, 1), weight=1, uniform="preview")
        main.rowconfigure(1, weight=1)
        self.previews = PreviewPair(main, 2, ("Current depth map", "Comparison model"))
        for pane in (self.previews.source, self.previews.depth):
            pane.canvas.configure(background=color)
        self.previews.set_images(render_image(primary, "8-bit grayscale"))
        toolbar = ttk.Frame(main)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew")
        models = tuple(name for name in MODELS if name != model_name)
        self.model = tk.StringVar(value=models[0])
        self.heatmap = tk.BooleanVar()
        self.dropdown = ttk.Combobox(toolbar, values=models, textvariable=self.model, width=39,
                                      state="readonly")
        self.dropdown.pack(side="left")
        self.button = ttk.Button(toolbar, text=tr("Run comparison"), command=self.start)
        self.button.pack(side="left", padx=6)
        self.toggle = ttk.Checkbutton(toolbar, text=tr("Show disagreements"), variable=self.heatmap,
                                      command=self.render, state="disabled")
        self.toggle.pack(side="right")
        fullscreen_button(self.window, toolbar).pack(side="right", padx=5)
        self.status = tk.StringVar(value=f"Current: {model_name}. Pick a second model to compare.")
        footer = ttk.Frame(main)
        footer.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        theme_selector(footer)
        ttk.Label(footer, textvariable=self.status, wraplength=570).pack(side="left")
        self.window.grab_set()

    def start(self):
        if self.busy:
            return
        self.busy = True
        for widget in (self.dropdown, self.button, self.toggle):
            widget.state(["disabled"])
        self.status.set("Preparing model comparison…")
        Thread(target=self.compare, args=(self.model.get(),), daemon=True).start()
        self.window.after(75, self.check)

    def compare(self, name):
        try:
            other = self.other_prediction(name, self.results.put)
            heatmap = disagreement(self.primary, other, self.foreground)
            self.results.put(("done", (other, heatmap)))
        except ModelInstallCancelled:
            self.results.put(("cancelled", "Model installation cancelled. No model was downloaded."))
        except Exception as error:
            self.results.put(("error", str(error) or type(error).__name__))

    def check(self):
        try:
            event, payload = self.results.get_nowait()
        except Empty:
            self.window.after(75, self.check)
            return
        if event in ("progress", "install"):
            if event == "progress":
                self.status.set(payload)
            else:
                payload.show(self.window)
            self.window.after(75, self.check)
            return
        self.busy = False
        for widget in (self.dropdown, self.button):
            widget.state(["!disabled"])
        if self.other is not None:
            self.toggle.state(["!disabled"])
        if event == "cancelled":
            self.status.set(payload)
            return
        if event == "error":
            self.status.set("Comparison failed.")
            messagebox.showerror(tr("Compare models"), payload, parent=self.window)
            return
        other, heatmap = payload
        self.other, self.disagreement = render_image(other, "8-bit grayscale"), heatmap
        self.toggle.state(["!disabled"])
        self.render()

    def render(self):
        if self.other is None:
            return
        self.previews.depth.display(self.disagreement if self.heatmap.get() else self.other)
        self.status.set(
            "Warm areas show larger differences after aligning tonal ranges. This is not a confidence score."
            if self.heatmap.get() else "Compare the same feature in both maps; zoom and pan are linked."
        )

    def close(self):
        if self.busy:
            self.window.bell()
        else:
            self.window.destroy()


def disagreement(primary, other, foreground):
    def normalize(depth):
        sample = depth[::4, ::4]
        if foreground is not None:
            sample = sample[foreground[::4, ::4] != 0]
        if not sample.size:
            return np.zeros(depth.shape, dtype=np.float32)
        low, high = np.percentile(sample, (5, 95))
        return np.clip((depth.astype(np.float32) - low) / max(1, high - low), 0, 1)

    diff = np.abs(normalize(primary) - normalize(other))
    level = (np.minimum(diff * 3, 1) * 255).astype(np.uint8)
    color = cv2.applyColorMap(level, cv2.COLORMAP_INFERNO)
    if foreground is not None:
        color = cv2.copyTo(color, foreground)
    return Image.fromarray(cv2.cvtColor(color, cv2.COLOR_BGR2RGB))
