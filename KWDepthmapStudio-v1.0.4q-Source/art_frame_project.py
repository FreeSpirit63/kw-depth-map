# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from dataclasses import asdict, fields
import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from artwork_border import ArtFrame
from artwork import TRACE_DETAIL
from local_composition import Motif
from depth_output import atomic_output
from project_store import read_layer


def save_frame_project(path, label, frame, image, preview, svg, composition=None):
    with atomic_output(path) as temporary, ZipFile(temporary, "w") as bundle:
        manifest = {"format": 1, "label": label, "frame": asdict(frame)}
        if composition is not None:
            manifest["composition"] = {
                "base_label": composition.base.label, "detail": composition.detail,
                "motif": {field.name: getattr(composition.motif, field.name)
                          for field in fields(Motif) if field.name != "image"},
            }
            for name, part in (("motif", composition.motif.image), ("pattern", composition.base.image)):
                with bundle.open(f"{name}.png", "w") as file:
                    part.save(file, format="PNG")
            bundle.writestr("pattern.svg", composition.base.svg)
        bundle.writestr("frame.json", json.dumps(manifest))
        with bundle.open("image.png", "w") as file:
            image.save(file, format="PNG")
        if preview is not image:
            with bundle.open("preview.png", "w") as file:
                preview.save(file, format="PNG")
        if svg is not None:
            bundle.writestr("vector.svg", svg)


def load_frame_project(path, *, include_composition=False):
    with ZipFile(path) as bundle:
        if bundle.getinfo("frame.json").file_size > 64 * 1024:
            raise ValueError("Invalid border project settings.")
        data = json.loads(bundle.read("frame.json"))
        if data["format"] != 1 or not isinstance(data["label"], str):
            raise ValueError("Unsupported border project.")
        frame = ArtFrame(**data["frame"])
        image = read_layer(bundle, "image", ("RGB", "RGBA"))
        if image is None or image.width * image.height > 48_000_000:
            raise ValueError("The project has missing or oversized artwork.")
        frame.geometry(image.size)
        preview = read_layer(bundle, "preview", ("RGB", "RGBA"), image.size)
        svg = read_vector(bundle, "vector.svg")
        composition = None
        if include_composition and "composition" in data:
            config = data["composition"]
            stamp = read_layer(bundle, "motif", ("RGBA",))
            pattern = read_layer(bundle, "pattern", ("RGB", "RGBA"), image.size)
            pattern_svg = read_vector(bundle, "pattern.svg")
            if (stamp is None or max(stamp.size) > 2400 or pattern is None or pattern_svg is None
                    or config["detail"] not in TRACE_DETAIL or not isinstance(config["base_label"], str)):
                raise ValueError("Invalid artwork composition project.")
            composition = config["base_label"], pattern, pattern_svg, Motif(stamp, **config["motif"]), config["detail"]
    result = data["label"], frame, image, preview if preview is not None else image, svg
    return (*result, composition) if include_composition else result


def read_vector(bundle, name):
    try:
        info = bundle.getinfo(name)
    except KeyError:
        return None
    if info.file_size > 128 * 1024**2:
        raise ValueError("The project vector exceeds the size limit.")
    svg = bundle.read(info).decode("utf-8")
    if "<!" in svg:
        raise ValueError("Unsupported declarations in the project vector.")
    drawing = ET.fromstring(svg)
    allowed = {f"{{http://www.w3.org/2000/svg}}{tag}" for tag in
               ("svg", "g", "defs", "clipPath", "polygon", "path", "rect", "ellipse", "circle", "polyline")}
    attrs = {"width", "height", "viewBox", "preserveAspectRatio", "fill", "fill-rule", "d", "clip-rule",
             "clip-path", "points", "x", "y", "cx", "cy", "r", "rx", "ry", "id", "transform",
             "stroke", "stroke-width", "stroke-linejoin", "aria-label", "data-kw-section", "display"}
    for element in drawing.iter():
        if (element.tag not in allowed
                or any(key not in attrs or ("url(" in value.lower() and not value.startswith("url(#"))
                       for key, value in element.attrib.items())):
            raise ValueError("Unsupported elements in the project's vector layer.")
    return svg
