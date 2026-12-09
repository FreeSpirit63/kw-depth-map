# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr
from window_view import confirm_editor_close

from copy import deepcopy
from dataclasses import dataclass, replace
import tkinter as tk
from tkinter import ttk
from xml.etree import ElementTree as ET

from PIL import Image, ImageTk

from artwork import render_art_svg
from color_picker import ColorPicker, color_value


SVG = "{http://www.w3.org/2000/svg}"
ET.register_namespace("", SVG[1:-1])
SHAPES = {"path", "rect", "polygon", "ellipse", "circle", "polyline"}


@dataclass
class Section:
    name: str
    color: str
    visible: bool = True


class VectorSections:
    def __init__(self, svg):
        self.root = ET.fromstring(svg)
        self.parts = []
        self.assignment = []
        self.sections = {}
        self.section_parts = {}
        keys = {}

        def visit(parent, key=None, name=None, visible=True):
            children = []
            for node in parent:
                tag = node.tag.removeprefix(SVG)
                stored = node.get("data-kw-section")
                if tag == "g" and stored is not None:
                    visit(node, ("saved", stored), node.get("aria-label", "Section"),
                          node.get("display") != "none")
                    children.extend(node)
                    continue
                children.append(node)
                if tag in ("g", "svg"):
                    visit(node, key, name, visible)
                elif tag in SHAPES and node.get("fill", "").startswith("#"):
                    fill = node.get("fill").lower()
                    identity = key or ("backing" if node.get("id") == "trace-underpaint" else "fill", fill)
                    if identity not in keys:
                        keys[identity] = len(keys)
                        title = "Base coverage" if identity[0] == "backing" else f"Color {fill}"
                        self.sections[keys[identity]] = Section(name or title, fill, visible)
                        self.section_parts[keys[identity]] = []
                    group = keys[identity]
                    self.assignment.append(group)
                    self.section_parts[group].append(len(self.parts))
                    self.parts.append(node)
            parent[:] = children

        visit(self.root)

    def members(self, section):
        return self.section_parts[section]

    def split(self, section, index):
        parts = self.members(section)
        if len(parts) < 2:
            raise ValueError("This section already has one path.")
        new = len(self.sections)
        settings = self.sections[section]
        self.sections[new] = replace(settings, name=f"{settings.name} · path {index+1}")
        part = parts.pop(index)
        self.assignment[part] = new
        self.section_parts[new] = [part]
        return new

    def export(self, highlight=None, thumbnail=None):
        root = deepcopy(self.root)
        copies = dict(zip(self.root.iter(), root.iter()))
        indices = {copies[node]: i for i, node in enumerate(self.parts)}
        for parent in list(root.iter()):
            last_key, group = None, None
            children = []
            for child in parent:
                index = indices.get(child)
                if index is None:
                    children.append(child)
                    last_key = None
                    continue
                key = self.assignment[index]
                section = self.sections[key]
                child.set("fill", "#ff4d90" if index == highlight else section.color)
                if key != last_key or highlight is not None:
                    group = ET.Element(SVG+"g", {"data-kw-section": str(key), "aria-label": section.name})
                    if not section.visible and index != highlight:
                        group.set("display", "none")
                    children.append(group)
                group.append(child)
                last_key = key
            parent[:] = children
        if thumbnail:
            root.set("width", str(thumbnail[0]))
            root.set("height", str(thumbnail[1]))
        return ET.tostring(root, encoding="unicode")


class VectorSectionEditor:
    def __init__(self, parent, image, svg, commit):
        self.vector = VectorSections(svg)
        if not self.vector.sections:
            raise ValueError("No editable color paths were found in this SVG.")
        self.window = tk.Toplevel(parent)
        self.window.title(tr("Artwork Studio · Vector sections"))
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.request_close)
        self.original_sections = {key: replace(section) for key, section in self.vector.sections.items()}
        self.commit = commit
        self.current = next(iter(self.vector.sections))
        self.loading = False
        self.pending = None
        panel = ttk.Frame(self.window, padding=12)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Review sections by color. Highlight a path to find it in the artwork, "
                  "then split it into its own section if you want to edit it separately.", wraplength=800).grid(
            row=0, columnspan=3, sticky="w", pady=(0, 6))
        self.list = ttk.Treeview(panel, columns=("color", "paths", "visible"), height=9, selectmode="browse")
        self.list.heading("#0", text=tr("Section"))
        self.list.column("#0", width=174)
        for name, width in (("color", 75), ("paths", 48), ("visible", 60)):
            self.list.heading(name, text=name.title())
            self.list.column(name, width=width)
        self.list.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(panel, command=self.list.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.list.configure(yscrollcommand=scroll.set)
        self.canvas = tk.Canvas(panel, width=530, height=420, background="#354251", highlightthickness=0)
        self.canvas.grid(row=1, column=2, rowspan=3, padx=(12, 0))
        scale = min(515/image.width, 405/image.height, 1)
        self.preview_size = tuple(max(1, round(edge*scale)) for edge in image.size)
        self.source_preview = image.resize(self.preview_size, Image.Resampling.LANCZOS)
        self.show_source = tk.BooleanVar()
        ttk.Checkbutton(panel, text=tr("Show source image"), variable=self.show_source,
                        command=self.schedule).grid(row=3, column=2, sticky="w")
        controls = ttk.Frame(panel)
        controls.grid(row=2, column=0, sticky="ew", pady=6)
        self.name = tk.StringVar()
        self.color = tk.StringVar()
        self.visible = tk.BooleanVar()
        self.path = tk.StringVar(value="1")
        self.highlight = tk.BooleanVar()
        ttk.Label(controls, text=tr("Section name")).grid(row=0, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.name).grid(row=0, column=1, columnspan=2, sticky="ew")
        ColorPicker(controls, self.color, {}, "Section color").grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(controls, text=tr("Visible"), variable=self.visible).grid(row=1, column=2, sticky="w")
        ttk.Label(controls, text=tr("Path number")).grid(row=2, column=0, sticky="w")
        self.path_box = ttk.Spinbox(controls, textvariable=self.path, from_=1, to=1, width=6)
        self.path_box.grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(controls, text=tr("Highlight path"), variable=self.highlight).grid(row=2, column=2, sticky="w")
        ttk.Button(controls, text=tr("Split path into new section"), command=self.split).grid(
            row=3, column=0, columnspan=3, sticky="w")
        self.status = tk.StringVar()
        ttk.Label(panel, textvariable=self.status, wraplength=350).grid(row=3, column=0, sticky="w")
        ttk.Button(panel, text=tr("Cancel"), command=self.close).grid(row=4, column=0, sticky="w", pady=8)
        self.apply_button = ttk.Button(panel, text=tr("Apply sections"), command=self.apply)
        self.apply_button.grid(row=4, column=2, sticky="e")
        for key in self.vector.sections:
            self.list.insert("", "end", iid=str(key))
            self.update_row(key)
        self.list.bind("<<TreeviewSelect>>", self.select)
        for variable in (self.name, self.color, self.visible):
            variable.trace_add("write", self.edit)
        for variable in (self.path, self.highlight):
            variable.trace_add("write", self.schedule)
        self.list.selection_set(str(self.current))
        self.select()
        self.window.grab_set()

    def update_row(self, key):
        section = self.vector.sections[key]
        self.list.item(str(key), text=section.name,
                       values=(section.color, len(self.vector.members(key)), "Yes" if section.visible else "No"))

    def select(self, _event=None):
        selected = self.list.selection()
        if not selected:
            return
        self.loading = True
        self.current = int(selected[0])
        section = self.vector.sections[self.current]
        self.name.set(section.name)
        self.color.set(section.color)
        self.visible.set(section.visible)
        self.path.set("1")
        self.path_box.configure(to=len(self.vector.members(self.current)))
        self.loading = False
        self.apply_button.state(["!disabled"])
        self.schedule()

    def edit(self, *_):
        if self.loading:
            return
        try:
            color = color_value(self.color.get(), {})
        except ValueError:
            self.status.set("Enter a valid hex color or choose a swatch.")
            self.apply_button.state(["disabled"])
            return
        name = self.name.get().strip() or "Unnamed section"
        self.vector.sections[self.current] = Section(name, color, self.visible.get())
        self.update_row(self.current)
        self.apply_button.state(["!disabled"])
        self.schedule()

    def member_index(self):
        try:
            index = int(self.path.get())-1
            if 0 <= index < len(self.vector.members(self.current)):
                return index
        except ValueError:
            pass
        raise ValueError("Enter a path number within the selected section.")

    def split(self):
        try:
            before = self.current
            key = self.vector.split(before, self.member_index())
        except ValueError as error:
            self.status.set(str(error))
            return
        self.update_row(before)
        self.list.insert("", "end", iid=str(key))
        self.update_row(key)
        self.list.selection_set(str(key))
        self.select()

    def schedule(self, *_):
        if self.pending is None:
            self.pending = self.window.after(75, self.redraw)

    def redraw(self):
        self.pending = None
        try:
            highlighted = self.vector.members(self.current)[self.member_index()] if self.highlight.get() else None
            svg = self.vector.export(highlighted, self.preview_size)
            image = self.source_preview if self.show_source.get() else render_art_svg(svg)
        except (ValueError, RuntimeError) as error:
            self.status.set(str(error))
            return
        self.photo = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.canvas.create_image(265, 210, image=self.photo)
        self.status.set(f"{len(self.vector.sections):,} editable sections · {len(self.vector.parts):,} paths")

    def apply(self):
        self.close()
        self.commit(self.vector)

    def request_close(self):
        confirm_editor_close(self.window, self.vector.sections != self.original_sections, self.apply, self.close)

    def close(self):
        if self.pending is not None:
            self.window.after_cancel(self.pending)
        parent = self.window.master
        self.window.destroy()
        parent.grab_set()
