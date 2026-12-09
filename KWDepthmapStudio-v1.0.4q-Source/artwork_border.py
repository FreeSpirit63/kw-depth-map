# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import math
import re
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageChops, ImageDraw


BORDER_SHAPES = ("None", "Rectangle", "Rounded rectangle", "Oval", "Circle", "Hexagon", "Diamond", "Shield")
STANDALONE_SHAPES = (*BORDER_SHAPES[1:], "Octagon", "Arch", "Heart", "Capsule", "Beveled plaque")
BORDER_STYLES = ("Solid", "Double line", "Dashed stitch", "Beaded", "Rope", "Celtic braid",
                 "Greek key", "Art Deco", "Floral", "Triple line", "Chevron", "Scalloped", "Diamond link",
                 "Pearl & dash", "Sunburst ribs", "Laurel", "Crown points", "Woven ribbon",
                 "Star studs", "Stepped deco", "Rivet band")
BORDER_PLACEMENTS = ("Outside frame", "Integrated", "Shape cutout")
BORDER_COLORS = {"White": "#ffffff", "Black": "#000000", "Brass": "#d4ab5e", "Silver": "#c9d3dc"}


@dataclass(frozen=True)
class FrameGeometry:
    canvas: tuple
    frame: tuple
    image_xy: tuple
    frame_xy: tuple

    def scaled(self, ratio):
        def size(pair):
            return tuple(max(1, round(value * ratio)) for value in pair)
        def offset(pair):
            return tuple(round(value * ratio) for value in pair)
        return FrameGeometry(size(self.canvas), size(self.frame), offset(self.image_xy), offset(self.frame_xy))


@dataclass(frozen=True)
class ArtFrame:
    shape: str = "Rectangle"
    width: int = 24
    color: str = "#ffffff"
    style: str = "Solid"
    placement: str = "Outside frame"
    scale: int = 100
    dx: int = 0
    dy: int = 0

    def __post_init__(self):
        if self.shape not in BORDER_SHAPES or self.placement not in BORDER_PLACEMENTS:
            raise ValueError("Unknown frame shape or placement.")
        if self.shape == "None":
            return
        if self.style not in BORDER_STYLES or not re.fullmatch(r"#[A-Fa-f0-9]{6}", self.color):
            raise ValueError("Invalid frame style or color.")
        minimum = 100 if self.placement == "Outside frame" else 25
        for value, low, high, label in ((self.width, 1, 128, "Thickness (px)"),
                                        (self.scale, minimum, 200, "Frame size (%)"),
                                        (self.dx, -2048, 2048, "Horizontal position (px)"),
                                        (self.dy, -2048, 2048, "Vertical position (px)")):
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{label} must be a whole number between {low} and {high}.")

    def geometry(self, size):
        width, height = size
        if self.shape == "None":
            return FrameGeometry(size, size, (0, 0), (0, 0))
        relative = self.scale / 100
        if self.placement == "Outside frame":
            safe_size = width + 2 * abs(self.dx), height + 2 * abs(self.dy)
            px, py = frame_padding(self.shape, self.width, safe_size, self.placement, self.style)
            fw, fh = round((safe_size[0] + 2 * px) * relative), round((safe_size[1] + 2 * py) * relative)
            frame = fw, fh
            geometry = FrameGeometry(frame, frame, ((fw - width) // 2 - self.dx, (fh - height) // 2 - self.dy),
                                     (0, 0))
        else:
            fw = max(self.width + 2, round(width * relative))
            fh = max(self.width + 2, round(height * relative))
            left, top = (width - fw) // 2 + self.dx, (height - fh) // 2 + self.dy
            ix, iy = max(0, -left), max(0, -top)
            canvas = max(width, left + fw) + ix, max(height, top + fh) + iy
            geometry = FrameGeometry(canvas, (fw, fh), (ix, iy), (left + ix, top + iy))
        if math.prod(geometry.canvas) > 48_000_000:
            raise ValueError("The framed canvas exceeds 48 megapixels. Reduce its size or offset.")
        return geometry


def frame_padding(shape, band, size, placement, style="Solid"):
    if placement != "Outside frame":
        return (0, 0)
    width, height = size
    if shape == "Circle":
        radius = math.hypot(width, height) / 2
        pad_x, pad_y = (band + math.ceil(radius - edge / 2) + 2 for edge in size)
    elif shape == "Oval":
        pad_x, pad_y = (band + math.ceil(edge * (math.sqrt(2) - 1) / 2) + 2 for edge in size)
    elif shape in ("Hexagon", "Diamond", "Shield"):
        pad_x, pad_y = band + width // 2 + 2, band + height // 2 + 2
    elif shape == "Rounded rectangle":
        margin = math.ceil(min(size) * 0.045) + 2
        pad_x = pad_y = band + margin
    else:
        if style == "Solid":
            return band, band
        pad_x = pad_y = band

    # All artwork frame shapes are convex. When every source corner is far
    # enough inside each edge, even inward-offset decorations stay outside it.
    clearance = band / 2 + 1 if style == "Solid" else .85 * band + 2
    while True:
        outline = perimeter(shape, (width + 2*pad_x, height + 2*pad_y), band)
        edges = np.diff(outline, axis=0)
        lengths = np.linalg.norm(edges, axis=1)
        valid = lengths > 1e-8
        inward = np.column_stack((-edges[valid, 1], edges[valid, 0])) / lengths[valid, None]
        corners = np.array(((pad_x, pad_y), (pad_x + width, pad_y),
                            (pad_x + width, pad_y + height), (pad_x, pad_y + height)))
        distance = ((corners[:, None] - outline[:-1][valid]) * inward).sum(axis=2).min()
        if distance >= clearance:
            return pad_x, pad_y
        extra = max(1, math.ceil(clearance - distance))
        pad_x += extra
        pad_y += extra


def perimeter(shape, size, band):
    width, height = size
    cx, cy = width / 2, height / 2
    rx, ry = (width - band) / 2, (height - band) / 2
    if shape in ("Circle", "Oval"):
        if shape == "Circle":
            rx = ry = min(rx, ry)
        angles = np.linspace(0, 2 * np.pi, 241)
        return np.column_stack((cx + rx * np.cos(angles), cy + ry * np.sin(angles)))
    if shape in ("Rounded rectangle", "Capsule"):
        radius = min(rx, ry) * (.999 if shape == "Capsule" else .22)
        corners = ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270))
        arcs = []
        for x, y, degrees in corners:
            angles = np.deg2rad(np.linspace(degrees, degrees + 90, 25))
            arcs.extend(np.column_stack((
                cx + x * (rx - radius) + radius * np.cos(angles),
                cy + y * (ry - radius) + radius * np.sin(angles),
            )))
        return np.array([*arcs, arcs[0]])
    if shape == "Arch":
        angles = np.linspace(np.pi, 2 * np.pi, 97)
        arc = np.column_stack((cx + rx * np.cos(angles), cy - ry * .12 + ry * .88 * np.sin(angles)))
        return np.vstack((arc, (cx + rx, cy + ry), (cx - rx, cy + ry), arc[0]))
    if shape == "Heart":
        angle = np.linspace(0, math.tau, 241)
        x = np.sin(angle) ** 3
        y = -(13 * np.cos(angle) - 5 * np.cos(2 * angle)
              - 2 * np.cos(3 * angle) - np.cos(4 * angle))
        y = 2 * (y - y.min()) / np.ptp(y) - 1
        return np.column_stack((cx + rx * x, cy + ry * y))
    shapes = {
        "Rectangle": ((-1, -1), (1, -1), (1, 1), (-1, 1)),
        "Hexagon": ((-.57, -1), (.57, -1), (1, 0), (.57, 1), (-.57, 1), (-1, 0)),
        "Diamond": ((0, -1), (1, 0), (0, 1), (-1, 0)),
        "Shield": ((-1, -1), (1, -1), (1, .2), (.67, .62), (0, 1), (-.67, .62), (-1, .2)),
        "Octagon": ((-.55, -1), (.55, -1), (1, -.55), (1, .55), (.55, 1), (-.55, 1), (-1, .55), (-1, -.55)),
        "Beveled plaque": ((-.83, -1), (.83, -1), (1, -.72), (1, .72), (.83, 1),
                           (-.83, 1), (-1, .72), (-1, -.72)),
    }
    points = shapes[shape]
    return np.array((*points, points[0])) * (rx, ry) + (cx, cy)


def polygon_path(points):
    return "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in points[:-1]) + " Z"


def cutout_mask(image, outline):
    mask = Image.new("L", image.size)
    ImageDraw.Draw(mask).polygon([tuple(point) for point in outline[:-1]], fill=255)
    result = image.convert("RGBA")
    result.putalpha(ImageChops.multiply(result.getchannel("A"), mask))
    return result


def cut_svg(size, shape, band, width_mm, opening=False, geometry=None):
    outline = perimeter(shape, geometry.frame if geometry else size, 0)
    if geometry:
        outline += geometry.frame_xy
    low = outline.min(axis=0)
    width, height = np.ptp(outline, axis=0)
    origin = (0, 0) if geometry else low
    paths = []
    if opening:
        # Scale the opening toward the center without altering the outer cut.
        inset = band * 2
        if inset * 2 >= min(width, height):
            raise ValueError("The frame is too wide for an inner opening. Reduce the border width.")
        center = low + (width / 2, height / 2)
        inner = center + (outline - center) * (1 - 2 * inset / width, 1 - 2 * inset / height)
        paths.append(("inner-cut", polygon_path(inner - origin)))
    paths.append(("outer-cut", polygon_path(outline - origin)))
    unit_scale = width_mm / width
    page_width, page_height = geometry.canvas if geometry else (width, height)
    stroke = 0.1 * width / width_mm
    lines = "\n".join(f'<path id="{label}" d="{path}"/>' for label, path in paths)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_width * unit_scale:.6g}mm" height="{page_height * unit_scale:.6g}mm" '
        f'viewBox="0 0 {page_width:.6f} {page_height:.6f}">\n'
        f'<g fill="none" stroke="#ff0000" stroke-width="{stroke:.6f}">\n{lines}\n</g>\n</svg>\n'
    )


def draw_border(image, shape, band, color, style, *, vector=True, paint=True):
    draw = ImageDraw.Draw(image) if paint else None
    path = perimeter(shape, image.size, band)
    path = path[np.r_[True, np.linalg.norm(np.diff(path, axis=0), axis=1) > 1e-8]]
    if np.linalg.norm(path[0] - path[-1]) > 1e-8:
        path = np.vstack((path, path[0]))
    else:
        path[-1] = path[0]
    traveled = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    total = traveled[-1]
    elements = []

    def sample(distance, offset=0):
        distance = np.asarray(distance) % total
        edges = np.searchsorted(traveled, distance, side="right") - 1
        segment = path[edges + 1] - path[edges]
        unit = segment / (traveled[edges + 1] - traveled[edges])[..., None]
        normals = np.stack((-unit[..., 1], unit[..., 0]), axis=-1)
        return path[edges] + unit * (distance - traveled[edges])[..., None] + normals * np.asarray(offset)[..., None]

    def line(points, thick):
        weight = max(1, round(thick))
        coordinates = [tuple(point) for point in np.round(points, 2)]
        if draw is not None:
            draw.line(coordinates, fill=color, width=weight, joint="curve")
        if not vector:
            return
        encoded = " ".join(f"{x:g},{y:g}" for x, y in coordinates)
        elements.append(f'<polyline points="{encoded}" fill="none" stroke="{color}" '
                        f'stroke-width="{weight}" stroke-linejoin="round"/>')

    def dot(center, radius):
        x, y = center
        radius = max(.55, radius)
        if draw is not None:
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
        if vector:
            elements.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius:.2f}" fill="{color}"/>')

    cycles = max(4, round(total / max(7, band * 1.4)))
    repeat = total / cycles
    # Sample strokes around corners so decorative lines follow the same outline.
    resolution = max(4, min(9, math.ceil(repeat / 4)))
    distances = np.linspace(0, total, cycles * resolution + 1)
    phase = distances / repeat * math.tau
    spacing = max(1, band * .26)
    if style == "Solid":
        line(path, band)
    elif style == "Double line":
        for offset in (-spacing, spacing):
            line(offset_outline(path, offset), band * .23)
    elif style == "Triple line":
        for offset, weight in ((-spacing, .12), (0, .22), (spacing, .12)):
            line(offset_outline(path, offset), band * weight)
    elif style == "Scalloped":
        line(sample(distances, -np.abs(np.sin(phase / 2)) * spacing), band * .25)
        line(offset_outline(path, spacing), band * .12)
    elif style in ("Dashed stitch", "Beaded", "Greek key", "Floral"):
        for index in range(cycles):
            start = index * repeat
            if style == "Dashed stitch":
                line(sample(np.linspace(start + repeat * .17, start + repeat * .72, 6)), band * .32)
            elif style == "Beaded":
                dot(sample(start + repeat / 2), band * .28)
            elif style == "Greek key":
                steps = np.array((.04, .04, .88, .88, .34, .34, .68, .68))
                offsets = np.array((-.32, .32, .32, -.32, -.32, .08, .08, -.12)) * band
                line(sample(start + repeat * steps, offsets), band * .12)
            else:
                center = start + repeat / 2
                for position, offset in ((.31, 0), (.69, 0), (.5, -spacing), (.5, spacing)):
                    dot(sample(start + repeat * position, offset), band * .13)
                dot(sample(center), band * .10)
    elif style == "Art Deco":
        line(offset_outline(path, -spacing), band * .12)
        line(offset_outline(path, spacing), band * .12)
        for index in range(cycles):
            start = index * repeat
            line(sample(start + repeat * np.array((.14, .50, .86, .50, .14)),
                        np.array((0, -.19, 0, .19, 0)) * band), band * .12)
    elif style == "Celtic braid":
        line(sample(distances, np.sin(phase) * spacing), band * .16)
        line(sample(distances, -np.sin(phase) * spacing), band * .16)
        line(offset_outline(path, band * .42), band * .10)
    elif style == "Rope":
        for offset in (-spacing, spacing):
            line(offset_outline(path, offset), band * .17)
        for index in range(cycles):
            start = index * repeat
            line(sample(start + repeat * np.array((.21, .39, .63)),
                        np.array((-spacing, 0, spacing))), band * .22)
    elif style in ("Laurel", "Crown points", "Woven ribbon", "Star studs", "Stepped deco", "Rivet band"):
        if style in ("Laurel", "Rivet band"):
            line(offset_outline(path, 0 if style == "Laurel" else -spacing), band * .12)
        if style in ("Stepped deco", "Rivet band"):
            line(offset_outline(path, spacing), band * .12)
        for index in range(cycles):
            start = index * repeat
            if style == "Laurel":
                for offset in (-spacing, spacing):
                    line(sample(start + repeat * np.array((.18, .53, .78)),
                                np.array((0, offset, 0))), band * .13)
            elif style == "Crown points":
                line(sample(start + repeat * np.array((0, .2, .35, .5, .65, .8, 1)),
                            np.array((.65, -.5, .35, -.98, .35, -.5, .65)) * spacing), band * .14)
            elif style == "Woven ribbon":
                side = -1 if index % 2 else 1
                line(sample(start + repeat * np.array((0, .29, .71, 1)),
                            np.array((0, side, side, 0)) * spacing), band * .31)
            elif style == "Star studs":
                angles = np.linspace(0, math.tau, 11)
                radii = np.array([1 if point % 2 == 0 else .44 for point in range(11)])
                line(sample(start + repeat * .5 + np.cos(angles) * radii * spacing,
                            np.sin(angles) * radii * spacing), band * .12)
            elif style == "Stepped deco":
                line(sample(start + repeat * np.array((.08, .08, .29, .29, .71, .71, .92, .92)),
                            np.array((0, 1, 1, -1, -1, 1, 1, 0)) * spacing), band * .13)
            else:
                dot(sample(start + repeat * .5), band * .19)
    else:
        for index in range(cycles):
            start = index * repeat
            if style == "Chevron":
                line(sample(start + repeat * np.array((.18, .57, .18)),
                            np.array((-spacing, 0, spacing))), band * .16)
            elif style == "Diamond link":
                line(sample(start + repeat * np.array((.03, .50, .97, .50, .03)),
                            np.array((0, -spacing, 0, spacing, 0))), band * .15)
            elif style == "Pearl & dash":
                dot(sample(start + repeat * .2), band * .22)
                line(sample(start + repeat * np.array((.43, .84))), band * .17)
            else:
                for position in (.14, .35, .56, .77):
                    length = spacing * (1.45 if position == .14 else .86)
                    line(sample(start + repeat * np.array((position, position)), (-length, length)), band * .12)
    return "\n".join(elements)


def offset_outline(path, offset):
    points = path[:-1]
    edges = np.roll(points, -1, axis=0) - points
    edges = edges / np.linalg.norm(edges, axis=1)[:, None]
    forward = np.stack((-edges[:, 1], edges[:, 0]), axis=1)
    bisector = forward + np.roll(forward, 1, axis=0)
    divisor = np.maximum(np.sum(bisector * forward, axis=1), .65)
    inset = points + offset * bisector / divisor[:, None]
    return np.concatenate((inset, inset[:1]))
