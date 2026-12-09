# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from io import BytesIO
import gzip
import math
from pathlib import Path
from random import Random
import re
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageOps


TILE_STYLES = ("Offset motifs", "Diamond lattice", "Scattered motifs", "Waves", "Checker weave",
               "Bold florals", "Honeycomb", "Chevron bands", "Interlocking arcs", "Scallop fans",
               "Sunburst medallions", "Crosshatch", "Greek key", "Greek laurel",
               "Botanical sprigs", "Lotus petals", "Art Deco fans", "Celtic knots", "Moroccan stars", "Ocean ripples")
LAYOUT_MASKS = ("Auto detect", "SVG fill / transparency", "Enclosed outlines", "Dark areas", "Light areas")
SVG_NS = "http://www.w3.org/2000/svg"
SVG_UNITS = {"": 1, "px": 1, "in": 96, "cm": 96 / 2.54, "mm": 96 / 25.4, "pt": 96 / 72, "pc": 16,
             "q": 96 / 101.6}


def load_design(path):
    path = Path(path)
    if path.suffix.lower() not in (".svg", ".svgz"):
        with Image.open(path) as image:
            result = ImageOps.exif_transpose(image).convert("RGBA")
            result.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
            return result

    import resvg_py

    with path.open("rb") as file:
        if file.peek(2)[:2] == b"\x1f\x8b":
            with gzip.GzipFile(fileobj=file) as compressed:
                data = compressed.read(4_000_001)
        else:
            data = file.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError("Choose an SVG smaller than 4 MB.")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    elif data.startswith((b"<\x00", b"\x00<")):
        text = data.decode("utf-16-le" if data[0] == 60 else "utf-16-be")
    else:
        declaration = re.match(br"\s*<\?xml[^>]*encoding\s*=\s*['\"]([A-Za-z0-9_.-]+)", data[:300])
        encoding = declaration[1].decode("ascii").lower() if declaration else "utf-8-sig"
        if encoding not in ("utf-8", "utf-8-sig", "us-ascii", "iso-8859-1", "windows-1252"):
            raise ValueError("Save the SVG with UTF-8 or UTF-16 encoding and try again.")
        text = data.decode(encoding).lstrip("\ufeff")
    # Older editors emit a standard external SVG declaration. Remove it without resolving its URL.
    text = re.sub(r"<!DOCTYPE\s+svg\s+PUBLIC\s+['\"]-//W3C//DTD SVG [^'\"]+['\"]"
                  r"\s+['\"]https?://www\.w3\.org/Graphics/SVG/[^'\"\s]+['\"]\s*>", "", text,
                  flags=re.IGNORECASE)
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.IGNORECASE):
        raise ValueError("SVG document types and entities are not supported.")
    try:
        tree = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"The SVG is not valid XML: {error}. Re-save it as Plain SVG.") from None
    if tree.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError("Choose an SVG vector file.")
    for element in tree.iter():
        if "}" not in element.tag:
            element.tag = f"{{{SVG_NS}}}{element.tag}"
        for attr, value in element.attrib.items():
            attr = attr.rsplit("}", 1)[-1]
            if attr == "href" and not value.strip().startswith(
                ("#", "data:image/png;", "data:image/jpeg;", "data:image/webp;")
            ):
                raise ValueError("Embed SVG artwork and images before importing; external links are not supported.")
    if re.search(r"@import", text, re.IGNORECASE) or any(
        not value.strip().strip("'\"").startswith("#")
        for value in re.findall(r"url\(\s*([^)]*)\)", text, flags=re.IGNORECASE)
    ):
        raise ValueError("External SVG styles and resources are not supported.")
    # Set a bounded raster target; the SVG stays local and is never uploaded.
    view = tree.get("viewBox", "").replace(",", " ").split()
    if len(view) == 4:
        width, height = map(float, view[2:])
    else:
        dimensions = []
        for name in ("width", "height"):
            value = re.fullmatch(r"\s*(\d*\.?\d+(?:[eE][+-]?\d+)?)\s*([a-z]*)\s*", tree.get(name, ""))
            dimensions.append(float(value[1]) * SVG_UNITS[value[2]] if value and value[2] in SVG_UNITS else 1024)
        width, height = dimensions
        tree.set("viewBox", f"0 0 {width:g} {height:g}")
    if not all(math.isfinite(value) and value > 0 for value in (width, height)):
        raise ValueError("The SVG has invalid dimensions.")
    scale = 2000 / max(width, height)
    tree.set("width", str(max(1, round(width * scale))))
    tree.set("height", str(max(1, round(height * scale))))
    rendered = resvg_py.svg_to_bytes(svg_string=ET.tostring(tree, encoding="unicode", default_namespace=None))
    with Image.open(BytesIO(rendered)) as image:
        result = image.convert("RGBA")
    if not result.getbbox():
        raise ValueError("The SVG rendered no visible artwork. Check the viewBox or save a Plain SVG with visible paths.")
    return result


def default_motif(pattern, color, side):
    image = Image.new("RGBA", (side, side))
    draw = ImageDraw.Draw(image)
    center = side / 2
    margin = side * .08
    if pattern == "Offset motifs":
        for dx, dy in ((0, -.22), (.22, 0), (0, .22), (-.22, 0)):
            x, y, r = center + dx * side, center + dy * side, side * .19
            draw.ellipse((x-r, y-r, x+r, y+r), outline=color, width=max(1, side // 18))
    elif pattern == "Diamond lattice":
        points = ((center, margin), (side-margin, center), (center, side-margin), (margin, center))
        draw.line((*points, points[0]), fill=color, width=max(1, side // 15), joint="curve")
    elif pattern == "Scattered motifs":
        points = []
        for index in range(10):
            angle = index * math.pi / 5
            radius = side * (.46 if index % 2 == 0 else .19)
            points.append((center + radius * math.sin(angle), center - radius * math.cos(angle)))
        draw.polygon(points, fill=color)
    elif pattern == "Bold florals":
        for angle in np.linspace(0, math.tau, 7)[:-1]:
            x, y = center + side * .25 * math.cos(angle), center + side * .25 * math.sin(angle)
            radius = side * .17
            draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)
        draw.ellipse((side*.32, side*.32, side*.68, side*.68), fill=color)
    elif pattern == "Honeycomb":
        points = [(center + side * .46 * math.cos(a), center + side * .46 * math.sin(a))
                  for a in np.linspace(0, math.tau, 7)]
        draw.line(points, fill=color, width=max(1, side // 10), joint="curve")
    elif pattern == "Chevron bands":
        for offset in (.10, .32, .54):
            draw.line(((margin, side*offset), (center, side*(offset+.32)), (side-margin, side*offset)),
                      fill=color, width=max(1, side // 12))
    elif pattern in ("Interlocking arcs", "Scallop fans"):
        for offset in (.1, .24, .38):
            draw.arc((side*offset, side*offset, side*(1-offset), side*(1-offset)),
                     0 if pattern == "Scallop fans" else 25, 180 if pattern == "Scallop fans" else 300,
                     fill=color, width=max(1, side // 13))
    elif pattern == "Sunburst medallions":
        for angle in np.linspace(0, math.tau, 13)[:-1]:
            dx, dy = math.cos(angle), math.sin(angle)
            draw.line(((center + side*.15*dx, center + side*.15*dy),
                       (center + side*.46*dx, center + side*.46*dy)), fill=color, width=max(1, side // 15))
        draw.ellipse((side*.34, side*.34, side*.66, side*.66), fill=color)
    elif pattern == "Crosshatch":
        for offset in (.24, .48, .72):
            draw.line(((margin, side*offset), (side-margin, side*(1-offset))),
                      fill=color, width=max(1, side // 17))
            draw.line(((side*offset, margin), (side*(1-offset), side-margin)),
                      fill=color, width=max(1, side // 17))
    elif pattern in ("Greek key", "Greek laurel", "Botanical sprigs"):
        line_width = max(1, side // 13)
        if pattern == "Greek key":
            offsets = ((.12, .85), (.12, .15), (.87, .15), (.87, .85),
                       (.37, .85), (.37, .38), (.65, .38), (.65, .63))
            draw.line([(side*x, side*y) for x, y in offsets], fill=color, width=line_width, joint="curve")
        else:
            draw.line((side*.25, side*.85, side*.77, side*.15), fill=color, width=max(1, side // 24))
            for step in range(4):
                x, y = side*(.3+.13*step), side*(.8-.175*step)
                dx = side * (.16 if step % 2 else -.16)
                points = ((x, y), (x+dx*.42, y-side*.18), (x+dx, y-side*.23), (x+dx*.8, y-side*.07))
                draw.polygon(points, fill=color)
                if pattern == "Greek laurel":
                    draw.polygon(tuple((2*x-px, py) for px, py in points), fill=color)
    elif pattern in ("Lotus petals", "Art Deco fans", "Ocean ripples"):
        for offset in (.08, .23, .38):
            draw.arc((side*offset, side*.12, side*(1-offset), side*.88),
                     185 if pattern == "Art Deco fans" else 205, 355 if pattern == "Art Deco fans" else 335,
                     fill=color, width=max(1, side // 17))
        if pattern == "Lotus petals":
            for left in (.12, .31, .50):
                draw.ellipse((side*left, side*.39, side*(left+.37), side*.83),
                             outline=color, width=max(1, side // 18))
        elif pattern == "Ocean ripples":
            for offset in (.38, .57, .75):
                draw.arc((side*.12, side*offset, side*.88, side*(offset+.20)),
                         0, 180, fill=color, width=max(1, side // 22))
    elif pattern == "Celtic knots":
        a = np.linspace(0, math.tau, 101)
        draw.line(list(zip(center + side*.41*np.sin(a), center + side*.33*np.sin(2*a))),
                  fill=color, width=max(1, side // 12), joint="curve")
        draw.line(list(zip(center + side*.33*np.sin(2*a), center + side*.41*np.sin(a))),
                  fill=color, width=max(1, side // 17), joint="curve")
    elif pattern == "Moroccan stars":
        points = [(center + side*(.45 if index % 2 == 0 else .23)*math.cos(index*math.pi/8),
                   center + side*(.45 if index % 2 == 0 else .23)*math.sin(index*math.pi/8))
                  for index in range(16)]
        draw.line((*points, points[0]), fill=color, width=max(1, side // 13), joint="curve")
    else:
        draw.rounded_rectangle((margin, side * .34, side-margin, side * .66), radius=side * .1, fill=color)
    return image


def design_tile(size, pattern, color, seed, density, motif_scale, design=None):
    """Create one periodic tile; all motifs crossing an edge also appear on its opposite edge."""
    width, height = size
    art = Image.new("RGBA", size)
    aspect = math.sqrt(width / height)
    columns = max(1, min(48, round(density * aspect)))
    rows = max(1, min(48, round(density / aspect)))
    dx, dy = width / columns, height / rows
    target = max(2, round(min(dx, dy) * motif_scale / 100))
    sprite = (ImageOps.contain(design, (target, target), Image.Resampling.LANCZOS)
              if design else default_motif(pattern, color, target))
    rng = Random(seed)
    offset_x, offset_y = dx * rng.uniform(-.2, .2), dy * rng.uniform(-.2, .2)
    rotations = [sprite.transpose(turn) for turn in
                 (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_180, Image.Transpose.ROTATE_270)]

    for row in range(rows):
        for column in range(columns):
            x, y = column * dx, row * dy
            stamp = sprite
            if pattern == "Offset motifs":
                x += dx * .5 * (row % 2)
            elif pattern == "Diamond lattice":
                x += dx * .5 * (row % 2)
                y += dy * .25
            elif pattern == "Scattered motifs":
                x += dx * rng.uniform(-.32, .32)
                y += dy * rng.uniform(-.32, .32)
                stamp = rng.choice((sprite, *rotations))
            elif pattern == "Waves":
                y += math.sin(column * math.tau / columns) * dy * .45
                stamp = rotations[(row + 1) % 3] if row % 2 else sprite
            else:
                x += dx * .5
                y += dy * .5
                stamp = rotations[0] if (row + column) % 2 else sprite
            stamp_wrapped(art, stamp, round(x + offset_x - stamp.width / 2),
                          round(y + offset_y - stamp.height / 2))
    return art


def stamp_wrapped(tile, sprite, x, y):
    width, height = tile.size
    x, y = x % width, y % height
    for left in (x - width, x):
        for top in (y - height, y):
            if left + sprite.width > 0 and top + sprite.height > 0:
                tile.alpha_composite(sprite, (left, top))


def apply_layout(pattern, layout, mode, invert=False):
    mask = layout_mask(layout, pattern.size, mode, invert)
    pattern.putalpha(ImageChops.multiply(pattern.getchannel("A"), mask))
    return pattern


def layout_mask(layout, size, mode, invert=False):
    alpha = layout.getchannel("A")
    ink = outline_ink(layout)
    shape = alpha
    if mode in ("Auto detect", "Enclosed outlines"):
        edges = (np.asarray(ink) >= 40).astype(np.uint8)
        count = cv2.countNonZero(edges)
        shape = ink
        if count:
            closed = enclosed_fill(edges)
            # A small raster gap can open an otherwise closed SVG contour.
            if cv2.countNonZero(closed) < count * 1.12:
                gap = max(1, min(7, round(max(layout.size) * .0025)))
                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (gap * 2 + 1, gap * 2 + 1))
                repaired = cv2.dilate(edges, kernel)
                filled = enclosed_fill(repaired)
                if cv2.countNonZero(filled) >= cv2.countNonZero(repaired) * 1.12:
                    closed = cv2.erode(filled, kernel)
            if mode == "Enclosed outlines" or cv2.countNonZero(closed) >= count * 2:
                shape = Image.fromarray(closed)
    elif mode != "SVG fill / transparency":
        tone = layout.convert("L")
        if mode == "Dark areas":
            tone = ImageOps.invert(tone)
        shape = ImageChops.multiply(alpha, tone)
    return fit_mask(shape, size, invert)


def enclosed_fill(edges):
    padded = np.pad(edges, 1)
    cv2.floodFill(padded, None, (0, 0), 2)
    return np.where(padded[1:-1, 1:-1] != 2, 255, 0).astype(np.uint8)


def fit_mask(shape, size, invert=False):
    shape = ImageOps.contain(shape, size, Image.Resampling.LANCZOS)
    mask = Image.new("L", size)
    mask.paste(shape, ((size[0] - shape.width) // 2, (size[1] - shape.height) // 2))
    return ImageOps.invert(mask) if invert else mask


def pattern_in_mask(mask, pattern, color, seed, density, motif_scale, design=None):
    result = Image.new("RGBA", mask.size)
    box = mask.getbbox()
    if box is not None:
        left, top, right, bottom = box
        tile = design_tile((right - left, bottom - top), pattern, color, seed, density, motif_scale, design)
        tile.putalpha(ImageChops.multiply(tile.getchannel("A"), mask.crop(box)))
        result.paste(tile, (left, top))
    return result


def outline_ink(layout):
    alpha = layout.getchannel("A")
    # A white SVG background is opaque, so its dark strokes must define the outline.
    if sum(alpha.histogram()[128:]) >= layout.width * layout.height * .995:
        return ImageChops.multiply(alpha, ImageOps.invert(layout.convert("L")))
    return alpha


def layout_guide(layout, size):
    fitted = ImageOps.contain(layout, size, Image.Resampling.LANCZOS)
    return mask_guide(fit_mask(outline_ink(fitted), size))


def mask_guide(mask):
    ink = np.asarray(mask)
    # Highlight boundaries even when the SVG contains large filled regions.
    edges = cv2.morphologyEx(np.pad(ink, 2), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))[2:-2, 2:-2]
    return Image.fromarray(edges)
