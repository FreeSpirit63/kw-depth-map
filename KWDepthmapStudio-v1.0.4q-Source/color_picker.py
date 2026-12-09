# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import re
import tkinter as tk
from tkinter import colorchooser, ttk


def color_value(name, palette):
    value = palette.get(name, name.strip())
    if re.fullmatch(r"#[0-9a-fA-F]{3}", value):
        value = "#" + "".join(character * 2 for character in value[1:])
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Select a color or enter a hex color such as #4080BF.")
    return value.lower()


class ColorPicker(ttk.Frame):
    """Presets, editable hex value, and a swatch opening the native RGB picker."""

    def __init__(self, parent, variable, palette, label, width=13):
        super().__init__(parent)
        self.variable = variable
        self.palette = palette
        self.label = label
        self.entry = ttk.Combobox(self, textvariable=variable, values=tuple(palette), width=width)
        self.entry.pack(side="left", fill="x", expand=True)
        self.swatch = tk.PhotoImage(master=self, width=18, height=14)
        self.button = ttk.Button(self, image=self.swatch, command=self.choose, padding=3)
        self.button.pack(side="left", padx=(3, 0))
        self.trace = variable.trace_add("write", self.update_swatch)
        self.update_swatch()

    def update_swatch(self, *_args):
        try:
            color = color_value(self.variable.get(), self.palette)
        except ValueError:
            self.swatch.blank()
            return
        self.swatch.put(color, to=(0, 0, 18, 14))

    def choose(self):
        try:
            initial = color_value(self.variable.get(), self.palette)
        except ValueError:
            initial = "#ffffff"
        _, chosen = colorchooser.askcolor(initial, title=self.label, parent=self.winfo_toplevel())
        if chosen:
            self.variable.set(chosen.lower())

    def state(self, statespec=None):
        if statespec is not None:
            self.entry.state(statespec)
            self.button.state(statespec)
        return super().state(statespec)

    def destroy(self):
        self.variable.trace_remove("write", self.trace)
        super().destroy()
