# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
import numpy as np
from PIL import Image


APP_NAME = "KWDepthmapStudio"
APP_VERSION = "1.0.4q"
APP_CREATOR = "Arthur Robert Schmitt"


@dataclass(frozen=True)
class Refinement:
    guide_strength: int = 35
    guide_radius: int = 8
    smoothing: float = 0.0
    sharpening: int = 0
    trim: float = 0.5
    black: int = 0
    white: int = 100
    gamma: float = 1.0
    invert: bool = False
    auto_correct: bool = False


IMAGE_FORMATS = (
    "16-bit grayscale",
    "8-bit grayscale",
    "Turbo color",
    "Viridis color",
    "Shaded relief",
)
VECTOR_STYLES = ("Filled bands", "Contour lines")


def refine_depth(prediction, image, settings, foreground=None, *, mask_output=True):
    if foreground is not None and not foreground.any() and mask_output:
        return np.zeros(foreground.shape, dtype="<u2")
    statistics_mask = foreground
    if foreground is not None and not foreground.any():
        statistics_mask = None
    depth = cv2.resize(prediction, image.size, interpolation=cv2.INTER_CUBIC)
    low, high = float(depth.min()), float(depth.max())
    if high > low:
        depth -= low
        depth /= high - low
    else:
        depth.fill(0)

    if settings.guide_strength and min(image.size) > 1:
        guide = np.asarray(image.convert("L"))
        radius = min(settings.guide_radius, min(image.size) - 1)
        # Limit the resolution of the filter's internal coefficient estimation,
        # while still applying those coefficients to the full-resolution guide.
        scale = min(1.0, max(2.0 / min(image.size), 1600 / max(image.size)))
        guided = cv2.ximgproc.guidedFilter(guide, depth, radius, 12.0**2, scale=scale)
        strength = settings.guide_strength / 100
        depth = cv2.addWeighted(depth, 1 - strength, guided, strength, 0)
    if settings.smoothing:
        depth = cv2.GaussianBlur(depth, (0, 0), settings.smoothing)
    if settings.sharpening:
        blurred = cv2.GaussianBlur(depth, (0, 0), 1.4)
        amount = settings.sharpening / 100
        depth = cv2.addWeighted(depth, 1 + amount, blurred, -amount, 0)
    if settings.auto_correct:
        from depth_quality import correct_depth

        depth = correct_depth(depth, image, foreground)

    low, high, _, _ = cv2.minMaxLoc(depth, mask=statistics_mask)
    if settings.trim:
        # A sampled percentile avoids sorting millions of pixels per edit.
        sample = depth[::3, ::3]
        if statistics_mask is not None:
            sample = sample[statistics_mask[::3, ::3] > 0]
        if sample.size:
            trimmed_low, trimmed_high = np.percentile(sample, (settings.trim, 100 - settings.trim))
            if trimmed_high > trimmed_low:
                low, high = float(trimmed_low), float(trimmed_high)
    if high > low:
        depth -= float(low)
        depth /= float(high - low)
    else:
        depth.fill(0)
    depth -= settings.black / 100
    depth /= (settings.white - settings.black) / 100
    np.clip(depth, 0, 1, out=depth)
    if settings.gamma != 1:
        np.power(depth, 1 / settings.gamma, out=depth)
    if settings.invert:
        np.subtract(1, depth, out=depth)
    depth *= 65535
    depth = np.rint(depth, out=depth).astype("<u2")
    return cv2.copyTo(depth, foreground) if foreground is not None and mask_output else depth


def render_image(depth, style, foreground=None):
    if style == "16-bit grayscale":
        return Image.fromarray(depth)
    if style == "Shaded relief":
        surface = depth.astype("float32") * (max(depth.shape) / 65535)
        dx = cv2.Sobel(surface, cv2.CV_32F, 1, 0, scale=0.25)
        dy = cv2.Sobel(surface, cv2.CV_32F, 0, 1, scale=0.25)
        shade = (0.83 + 0.40 * dx + 0.39 * dy) / np.sqrt(1 + dx**2 + dy**2)
        relief = (45 + 210 * np.clip(shade, 0, 1)).astype("uint8")
        return Image.fromarray(cv2.copyTo(relief, foreground) if foreground is not None else relief)

    gray = (depth >> 8).astype("uint8")
    if style == "8-bit grayscale":
        return Image.fromarray(gray)
    palette = {"Turbo color": cv2.COLORMAP_TURBO, "Viridis color": cv2.COLORMAP_VIRIDIS}
    color = cv2.applyColorMap(gray, palette[style])
    if foreground is not None:
        color = cv2.copyTo(color, foreground)
    return Image.fromarray(cv2.cvtColor(color, cv2.COLOR_BGR2RGB))


@contextmanager
def atomic_output(output):
    output = Path(output)
    with NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        yield temp_path
        temp_path.replace(output)
    finally:
        temp_path.unlink(missing_ok=True)


def save_image(depth, output, style, foreground=None):
    with atomic_output(output) as temp_path:
        render_image(depth, style, foreground).save(temp_path, format="PNG")


def contour_paths(mask, simplify, min_area):
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    retained = set()
    for index, contour in enumerate(contours):
        parent = hierarchy[0, index, 3]
        if (parent >= 0 and parent not in retained) or cv2.contourArea(contour) < min_area:
            continue
        points = cv2.approxPolyDP(contour, simplify, True).reshape(-1, 2)
        if len(points) < 3:
            continue
        retained.add(index)
        yield "M" + " ".join(f"{x},{y}" for x, y in points) + "Z "


def save_svg(depth, output, style, levels, simplify, min_area, foreground=None):
    height, width = depth.shape
    filled = style == "Filled bands"
    with atomic_output(output) as temp_path, temp_path.open("w", encoding="utf-8") as svg:
        svg.write(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}">\n'
            f"<title>{APP_NAME} contours</title>\n"
        )
        svg.write(f'<rect width="{width}" height="{height}" fill="#000000"/>\n')
        if foreground is not None:
            svg.write('<defs><clipPath id="subject"><path clip-rule="evenodd" d="')
            svg.writelines(contour_paths(foreground, 0, 0))
            svg.write('"/></clipPath></defs>\n<g clip-path="url(#subject)">\n')
        for level in range(1, levels + 1):
            mask = cv2.compare(depth, round(level * 65535 / (levels + 1)), cv2.CMP_GE)
            gray = round(level * 255 / levels)
            if filled:
                color = f"#{gray:02x}{gray:02x}{gray:02x}"
                appearance = f'fill="{color}" fill-rule="evenodd"'
            else:
                appearance = 'fill="none" stroke="#eeeeee" stroke-width="1"'
            svg.write(f'<g id="level-{level}" {appearance}>\n')
            svg.write('<path d="')
            svg.writelines(contour_paths(mask, simplify, min_area))
            svg.write('"/>\n</g>\n')
        if foreground is not None:
            svg.write("</g>\n")
        svg.write("</svg>\n")
