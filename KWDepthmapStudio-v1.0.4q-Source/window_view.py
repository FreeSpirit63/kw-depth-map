# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from threading import Event
from tkinter import messagebox, ttk


def confirm_editor_close(window, changed, apply, discard):
    if not changed:
        discard()
        return
    choice = messagebox.askyesnocancel(
        tr("Artwork editor changes"),
        tr("Apply your changes to the artwork before closing this editor?\n\n"
           "Yes: Apply changes. No: Discard them. Cancel: Keep editing."),
        default="yes", parent=window,
    )
    if choice is True:
        apply()
    elif choice is False:
        discard()


def theme_selector(parent):
    settings = getattr(parent._root(), "studio_theme", None)
    if settings is None:
        return
    variable, change = settings
    controls = ttk.Frame(parent)
    controls.pack(side="right", padx=(6, 0))
    ttk.Label(controls, text=tr("Theme")).pack(side="left", padx=(0, 4))
    picker = ttk.Combobox(controls, textvariable=variable, values=("Light", "Dark"),
                          width=6, state="readonly")
    picker.pack(side="left")
    picker.bind("<<ComboboxSelected>>", change)


class ModelInstallCancelled(Exception):
    pass


class ModelInstallRequest:
    def __init__(self, name, size):
        self.name = name
        self.size = size
        self.answered = Event()
        self.approved = False

    def wait_for_approval(self):
        self.answered.wait()
        if not self.approved:
            raise ModelInstallCancelled

    def show(self, parent):
        try:
            self.approved = messagebox.askokcancel(
                "Install depth model?",
                f"{self.name} is not installed.\n\n"
                f"Download size: about {self.size}. An internet connection is needed once; "
                "the model runs offline after installation.\n\n"
                "Select OK to install, or Cancel to keep your current result.",
                default="cancel", parent=parent,
            )
        finally:
            self.answered.set()


def fullscreen_button(window, parent):
    was_maximized = False

    def set_fullscreen(enabled):
        nonlocal was_maximized
        if enabled:
            was_maximized = window.state() == "zoomed"
        window.attributes("-fullscreen", enabled)
        if not enabled and was_maximized:
            window.state("zoomed")
        button.configure(text="Exit full screen" if enabled else "Full screen")

    def toggle(_event=None):
        set_fullscreen(not window.attributes("-fullscreen"))
        return "break"

    def exit_fullscreen(_event):
        if window.attributes("-fullscreen"):
            set_fullscreen(False)
            return "break"
        return None

    button = ttk.Button(parent, text=tr("Full screen"), command=toggle)
    window.bind("<F11>", toggle, add="+")
    window.bind("<Escape>", exit_fullscreen, add="+")
    return button
