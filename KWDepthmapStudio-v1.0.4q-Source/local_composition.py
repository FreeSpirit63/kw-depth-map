# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from dataclasses import dataclass
import math

import cv2
import numpy as np
from PIL import Image, ImageOps

from artwork import render_art_svg, svg_document, trace_art


MANDALA = "Mandala"
PLACEMENTS = ("Centerpiece", "Four corners", "Ring", "3 × 3 tile", MANDALA)
MANDALA_STYLES = ("Floral rosette", "Geometric rings", "Spiral petals")
TREATMENTS = ("Original color", "Grayscale", "Black & white")
CONTROLS = (
    ("x", "Move right (%)", -100, 100), ("y", "Move down (%)", -100, 100),
    ("scale", "Size (%)", 5, 100), ("angle", "Rotate (°)", -180, 180),
    ("stretch_x", "Width (%)", 25, 160), ("stretch_y", "Height (%)", 25, 160),
    ("bend", "Arch (%)", -60, 60), ("repeats", "Copies per ring", 2, 16),
    ("rings", "Mandala rings", 1, 4),
)


@dataclass(frozen=True)
class Motif:
    image: Image.Image
    name: str
    placement: str
    scale: int
    angle: int
    repeats: int
    x: int = 0
    y: int = 0
    stretch_x: int = 100
    stretch_y: int = 100
    bend: int = 0
    flip_x: bool = False
    flip_y: bool = False
    rings: int = 2
    mandala_style: str = MANDALA_STYLES[0]
    treatment: str = TREATMENTS[0]

    def __post_init__(self):
        if self.placement not in PLACEMENTS or not isinstance(self.name, str):
            raise ValueError("Invalid imported design settings.")
        if self.mandala_style not in MANDALA_STYLES or self.treatment not in TREATMENTS:
            raise ValueError("Invalid mandala style or image treatment.")
        if type(self.flip_x) is not bool or type(self.flip_y) is not bool:
            raise ValueError("Invalid imported design flip settings.")
        for key, label, low, high in CONTROLS:
            value = getattr(self, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{label} must be a whole number between {low} and {high}.")


def positions(size, stamp, motif):
    half_width, half_height = (edge / 2 for edge in size)
    x = max(0, half_width - stamp[0] / 2 - half_width * .06)
    y = max(0, half_height - stamp[1] / 2 - half_height * .06)
    placement = motif.placement
    if placement == "Centerpiece":
        points = ((0, 0),)
    elif placement == "Four corners":
        points = ((-x, -y), (x, -y), (-x, y), (x, y))
    elif placement == "Ring":
        points = tuple((x*math.cos(angle), y*math.sin(angle)) for angle in
                       (-math.pi/2 + index*math.tau/motif.repeats for index in range(motif.repeats)))
    elif placement == MANDALA:
        return mandala_positions(size, stamp, motif)
    else:
        points = tuple((dx, dy) for dy in (-y, 0, y) for dx in (-x, 0, x))
    return [(round(half_width+dx-stamp[0]/2), round(half_height+dy-stamp[1]/2), 0) for dx, dy in points]


def mandala_positions(size, stamp, motif):
    radius_max = min(size) * .46 - math.hypot(*stamp) / 2
    step = math.tau / motif.repeats
    locations = []
    for ring in range(motif.rings):
        radius = max(0, radius_max) * (ring+1) / motif.rings
        if motif.mandala_style == "Spiral petals":
            offset = ring * .38
        elif motif.mandala_style == "Floral rosette":
            offset = (ring % 2) * .5
        else:
            offset = 0
        for copy in range(motif.repeats):
            angle = (copy+offset)*step - math.pi/2
            rotate = round(math.degrees(angle)+90)
            if motif.mandala_style == "Geometric rings":
                rotate = ((copy + ring) % 2) * 90
            elif motif.mandala_style == "Spiral petals":
                rotate += 40
            x = round((size[0]-stamp[0])/2 + radius*math.cos(angle))
            y = round((size[1]-stamp[1])/2 + radius*math.sin(angle))
            locations.append((x, y, rotate % 360))
    return locations


def bend_stamp(stamp, amount):
    width, height = stamp.size
    lift = round(width * abs(amount) / 100)
    if not lift or width < 2:
        return stamp
    x = np.arange(width, dtype=np.float32)
    curve = lift * (2*x/(width-1)-1)**2
    if amount < 0:
        curve = lift - curve
    # Inverse warp: move each column vertically. Sampling premultiplied RGBA
    # prevents dark fringes on transparent artwork.
    target_height = height + lift
    y = np.arange(target_height, dtype=np.float32)[:, None] - curve[None, :]
    coordinates = np.broadcast_to(x, (target_height, width)).copy()
    rgba = np.asarray(stamp.convert("RGBa"))
    warped = cv2.remap(rgba, coordinates, y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
    return Image.frombytes("RGBa", (width, target_height), warped.tobytes()).convert("RGBA")


def motif_geometry(motif, size):
    # Reserve space between separate copies while still allowing an intentional overlap at large sizes.
    maximum = min(size) * motif.scale / 100
    if motif.placement == MANDALA:
        maximum *= min(.48, .85 / motif.rings)
    elif motif.placement != "Centerpiece":
        maximum *= .48
    stamp = ImageOps.contain(motif.image, (1536, 1536), Image.Resampling.LANCZOS)
    if motif.treatment != TREATMENTS[0]:
        alpha = stamp.getchannel("A")
        gray = stamp.convert("L")
        if motif.treatment == "Black & white":
            _, values = cv2.threshold(np.asarray(gray), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            gray = Image.fromarray(values)
        stamp = gray.convert("RGBA")
        stamp.putalpha(alpha)
    bounds = stamp.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("The imported design is fully transparent.")
    if motif.flip_x:
        stamp = ImageOps.mirror(stamp)
    if motif.flip_y:
        stamp = ImageOps.flip(stamp)
    if motif.angle and not motif.bend and motif.stretch_x == motif.stretch_y == 100:
        stamp = stamp.rotate(-motif.angle, Image.Resampling.BICUBIC, expand=True)
        stamp = stamp.crop(stamp.getchannel("A").getbbox())
        angle = 0
    else:
        stamp = stamp.crop(stamp.getchannel("A").getbbox())
        angle = motif.angle
    edge = max(2, round(maximum))
    stamp = ImageOps.contain(stamp, (edge, edge), Image.Resampling.LANCZOS)
    dimensions = (max(1, round(stamp.width * motif.stretch_x / 100)),
                  max(1, round(stamp.height * motif.stretch_y / 100)))
    if dimensions != stamp.size:
        stamp = stamp.resize(dimensions, Image.Resampling.LANCZOS)
    stamp = bend_stamp(stamp, motif.bend)
    if angle:
        stamp = stamp.rotate(-angle, Image.Resampling.BICUBIC, expand=True)
    dx, dy = (round(edge*offset/100) for edge, offset in zip(size, (motif.x, motif.y)))
    placements = [(x+dx, y+dy, angle) for x, y, angle in positions(size, stamp.size, motif)]
    return stamp, placements


def compose_raster(image, stamp, placements):
    composite = image.convert("RGBA")
    rotated = {0: stamp}
    for x, y, angle in placements:
        if angle not in rotated:
            rotated[angle] = stamp.rotate(-angle, Image.Resampling.BICUBIC, expand=True)
        sprite = rotated[angle]
        composite.alpha_composite(sprite, (x+(stamp.width-sprite.width)//2, y+(stamp.height-sprite.height)//2))
    return composite


def prepare_motif(motif, size, detail):
    stamp, placements = motif_geometry(motif, size)
    # Keep the original raster samples for PNG. A separate local trace supplies
    # real editable paths in the companion SVG.
    alpha = np.asarray(stamp.getchannel("A"))
    mask = np.where(alpha >= 128, 255, 0).astype(np.uint8) if alpha.min() < 255 else None
    if mask is not None and not mask.any():
        raise ValueError("The imported design is too faint to trace at this size. Increase the size.")
    _, svg = trace_art(stamp, "Detailed color", stamp.size, mask, detail, transparent=True)
    return stamp, svg, placements


def compose_motif(image, svg, prepared):
    stamp, motif_svg, placements = prepared
    original = compose_raster(image, stamp, placements)
    items = [svg]
    for i, (x, y, angle) in enumerate(placements):
        # Each repeated clip must have its own document-wide ID.
        vector = motif_svg.replace('"subject"', f'"motif-subject-{i}"').replace(
            'url(#subject)', f'url(#motif-subject-{i})')
        vector = vector.replace(' id="trace-underpaint"', "")
        transform = f"translate({x} {y})"
        if angle:
            transform += f" rotate({angle} {stamp.width/2:g} {stamp.height/2:g})"
        items.append(f'<g transform="{transform}">{vector}</g>')
    svg = svg_document(original.size, "\n".join(items))
    return original, render_art_svg(svg), svg
