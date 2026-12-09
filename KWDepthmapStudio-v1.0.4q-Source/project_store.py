# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from dataclasses import asdict
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

from depth_edits import BRUSHES, Stroke
from depth_output import atomic_output


MAX_MANIFEST = 32 * 1024**2
MAX_IMAGE_ENTRY = 384 * 1024**2


def save_project(path, source, image, alpha, base, foreground, settings, strokes, relief, cached_settings,
                 correction=None):
    with atomic_output(path) as temporary, ZipFile(temporary, "w") as bundle:
        bundle.writestr("project.json", json.dumps({
            "format": 1, "source": source.name, "settings": settings, "cached": cached_settings,
            "strokes": [asdict(stroke) for stroke in strokes], "relief": relief,
        }))
        for name, layer in (
            ("source", image), ("alpha", alpha),
            ("base", Image.fromarray(base) if base is not None else None),
            ("foreground", Image.fromarray(foreground) if foreground is not None else None),
        ):
            if layer is not None:
                with bundle.open(f"{name}.png", "w") as file:
                    layer.save(file, format="PNG")
        if correction is not None:
            for name, sign in (("raise", 1), ("lower", -1)):
                magnitude = np.maximum(correction * sign, 0).astype("<u2")
                if magnitude.any():
                    with bundle.open(f"optimization-{name}.png", "w") as file:
                        Image.fromarray(magnitude).save(file, format="PNG")


def load_project(path, *, include_optimization=False):
    with ZipFile(path) as bundle:
        if bundle.getinfo("project.json").file_size > MAX_MANIFEST:
            raise ValueError("Project settings are too large.")
        project = json.loads(bundle.read("project.json"))
        if project.get("format") != 1:
            raise ValueError("This project format is not supported.")
        image = read_layer(bundle, "source", ("RGB",))
        if image is None:
            raise ValueError("The project does not contain a source image.")
        alpha = read_layer(bundle, "alpha", ("L",), image.size)
        base = read_layer(bundle, "base", ("I;16",), image.size)
        foreground = read_layer(bundle, "foreground", ("L",), image.size)
        correction = None
        if include_optimization:
            for name, sign in (("raise", 1), ("lower", -1)):
                layer = read_layer(bundle, f"optimization-{name}", ("I;16",), image.size)
                if layer is not None:
                    delta = sign * np.array(layer, dtype=np.int32)
                    correction = delta if correction is None else correction + delta

    source = Path(project.get("source", "")).name
    if not source or source in (".", ".."):
        source = f"{path.stem}.png"
    strokes = []
    for item in project.get("strokes", []):
        stroke = Stroke(item["brush"], item["radius"], item["amount"],
                        tuple(tuple(point) for point in item["points"]), item.get("feather"))
        if (stroke.brush not in BRUSHES or type(stroke.radius) is not int
                or not 1 <= stroke.radius <= 1000 or type(stroke.amount) is not int
                or not 1 <= stroke.amount <= 100 or not stroke.points
                or (stroke.feather is not None and (type(stroke.feather) is not int or not 0 <= stroke.feather <= 100))
                or any(len(point) != 2 or any(type(value) is not int or not 0 <= value < bound
                       for value, bound in zip(point, image.size)) for point in stroke.points)):
            raise ValueError("The project includes an invalid brush stroke.")
        strokes.append(stroke)
    result = (
        Path(path).parent / source, image, alpha,
        np.array(base, dtype="<u2") if base is not None else None,
        np.array(foreground) if foreground is not None else None,
        project["settings"], tuple(strokes), project.get("relief", {}), project.get("cached"),
    )
    return (*result, correction) if include_optimization else result


def read_layer(bundle, name, modes, dimensions=None):
    try:
        info = bundle.getinfo(f"{name}.png")
    except KeyError:
        return None
    if info.file_size > MAX_IMAGE_ENTRY:
        raise ValueError("A project image exceeds the size limit.")
    with bundle.open(info) as file, Image.open(file, formats=["PNG"]) as layer:
        if layer.mode not in modes or (dimensions is not None and layer.size != dimensions):
            raise ValueError(f"The project's {name} image has an unexpected format or size.")
        return layer.copy()
