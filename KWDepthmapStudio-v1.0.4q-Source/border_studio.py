# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from studio_language import tr

from base64 import b64encode
from dataclasses import dataclass
from io import BytesIO
import math
from pathlib import Path
from queue import Empty, Queue
from random import choice, randint
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from xml.sax.saxutils import escape, quoteattr

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont, ImageOps, ImageTk

from artwork import SIZES, svg_document
from artwork_border import BORDER_STYLES, STANDALONE_SHAPES, cutout_mask, draw_border, perimeter, polygon_path
from border_patterns import LAYOUT_MASKS, TILE_STYLES, design_tile, layout_guide, layout_mask, load_design
from border_patterns import mask_guide, pattern_in_mask, stamp_wrapped
from depth_output import atomic_output
from color_picker import ColorPicker, color_value
from system_fonts import installed_fonts, refresh_installed_fonts
from window_view import fullscreen_button, theme_selector


BORDER_SIZES = {**SIZES, "A4 portrait · 2480 × 3508": (2480, 3508),
                "Square 4K · 4096 × 4096": (4096, 4096), "Custom": None}
PALETTES = {
    "Brass": "#b78a45", "Gold": "#d7ac39", "Rose gold": "#cc9284", "Copper": "#bf7751",
    "Bronze": "#99683f", "Silver": "#aeb8c8", "Steel": "#737f94", "Pewter": "#8b949b",
    "Slate": "#485263", "Onyx": "#23262a", "White": "#ffffff", "Black": "#000000",
    "Ivory": "#f0e1c2", "Walnut": "#775035", "Sandstone": "#d0ac76", "Forest": "#357247",
    "Sage": "#879b78", "Teal": "#308e89", "Navy": "#294569", "Sky blue": "#5898ce",
    "Violet": "#946eb3", "Burgundy": "#80394c", "Crimson": "#ab4346", "Coral": "#d8796d",
}
SHADES = ("Flat", "Soft vertical", "Soft horizontal", "Diagonal", "Center glow", "Edge glow",
          "Satin", "Polished metal", "Brushed metal", "Beveled", "Recessed", "Engraving", "Two-tone")
FRAME_PRESETS = {
    "Classic medal": ("Circle", "Beaded", "Gold", "Polished metal", .075),
    "Laurel portrait": ("Oval", "Laurel", "Brass", "Beveled", .09),
    "Nautical rope": ("Rounded rectangle", "Rope", "Copper", "Satin", .10),
    "Art Deco plaque": ("Beveled plaque", "Stepped deco", "Gold", "Polished metal", .085),
    "Riveted steel": ("Octagon", "Rivet band", "Steel", "Brushed metal", .09),
    "Celtic shield": ("Shield", "Celtic braid", "Bronze", "Recessed", .10),
    "Star badge": ("Circle", "Star studs", "Silver", "Beveled", .10),
    "Floral keepsake": ("Heart", "Floral", "Rose gold", "Diagonal", .085),
    "Clean engraving": ("Rectangle", "Double line", "White", "Flat", .045),
}
BACKGROUND_STYLES = ("None", "Solid color", *TILE_STYLES)
TEXT_POSITIONS = {"Top": .18, "Center": .50, "Bottom": .82, "On frame · top": .12,
                  "On frame · bottom": .92, "On frame · left": .50, "On frame · right": .50}
FRAME_ANCHORS = {"On frame · top": (.5, 0), "On frame · bottom": (.5, 1),
                 "On frame · left": (0, .5), "On frame · right": (1, .5)}


@dataclass(frozen=True)
class BorderText:
    value: str
    family: str
    size: int
    color: str
    position: str
    custom_position: tuple[float, float] | None = None
    follow_outline: bool = False
    twist: int = 0
    stretch: int = 100
    spacing: int = 0
    frame_fade: int = 0

    def frame_path(self, span, shape, band):
        outline = perimeter(shape, tuple(span), min(band, max(1, min(span) - 1)))
        starts = outline[:-1]
        segments = np.diff(outline, axis=0)
        lengths = np.linalg.norm(segments, axis=1)
        keep = lengths > 1e-8
        return starts[keep], segments[keep], lengths[keep]

    def frame_anchor(self, span, starts, segments, lengths):
        target = span * (self.custom_position or FRAME_ANCHORS[self.position])
        steps = np.clip(np.einsum("ij,ij->i", target - starts, segments) /
                        lengths**2, 0, 1)
        points = starts + steps[:, None] * segments
        index = np.argmin(np.sum((points - target) ** 2, axis=1))
        return index, steps[index], points[index]

    def placement(self, size, inset, band=0, shape=None):
        span = np.asarray(size) - 2 * inset
        pixels = max(1, round(min(span) * self.size / 100))
        if shape is None or self.position not in FRAME_ANCHORS:
            x, y = self.custom_position or (.5, TEXT_POSITIONS[self.position])
            return inset + span[0] * x, inset + span[1] * y, pixels, None
        starts, segments, lengths = self.frame_path(span, shape, band)
        index, _, point = self.frame_anchor(span, starts, segments, lengths)
        x, y = point + inset
        dx, dy = segments[index]
        angle = (math.degrees(math.atan2(dy, dx)) + 90) % 180 - 90
        return x, y, min(pixels, max(1, round(band * .85))), angle

    def glyphs(self, font, size, inset, band, shape):
        """Yield character, center, angle and horizontal scale in output pixels."""
        x, y, pixels, angle = self.placement(size, inset, band, shape)
        widths = np.array([font.getlength(letter) for letter in self.value])
        stretch = self.stretch / 100
        advances = widths * stretch
        offsets = np.cumsum(advances) - advances / 2 + np.arange(len(widths)) * pixels * self.spacing / 100
        extent = offsets[-1] + advances[-1] / 2
        offsets -= extent / 2
        if not self.follow_outline or angle is None:
            angle = (angle or 0) + self.twist
            radians = math.radians(angle)
            for letter, delta in zip(self.value, offsets):
                yield letter, x + delta * math.cos(radians), y + delta * math.sin(radians), angle, stretch
            return

        span = np.asarray(size) - 2 * inset
        starts, segments, lengths = self.frame_path(span, shape, band)
        index, step, _ = self.frame_anchor(span, starts, segments, lengths)
        cumulative = np.r_[0, np.cumsum(lengths)]
        direction = 1 if np.dot(segments[index], (math.cos(math.radians(angle)),
                                                 math.sin(math.radians(angle)))) >= 0 else -1
        anchor = cumulative[index] + step * lengths[index]
        fit = min(1, cumulative[-1] * .94 / max(extent, 1))
        positions = (anchor + direction * offsets * fit) % cumulative[-1]
        indices = np.searchsorted(cumulative[1:], positions, side="right")
        indices = np.minimum(indices, len(segments) - 1)
        for letter, distance, idx in zip(self.value, positions, indices):
            edge = segments[idx]
            gx, gy = starts[idx] + (distance - cumulative[idx]) / lengths[idx] * edge + inset
            dx, dy = edge * direction
            yield letter, gx, gy, math.degrees(math.atan2(dy, dx)) + self.twist, stretch * fit

    @property
    def advanced(self):
        return self.follow_outline or self.twist != 0 or self.stretch != 100 or self.spacing != 0


@dataclass(frozen=True)
class PatternBackground:
    style: str
    color: str
    motif_color: str
    density: int
    image_scale: int


@dataclass(frozen=True)
class Border:
    shape: str
    style: str
    size: tuple[int, int]
    width: int
    color: str
    shade: str
    inset: int = 0
    background: PatternBackground | None = None
    lettering: BorderText | None = None


@dataclass(frozen=True)
class Tile:
    size: tuple[int, int]
    pattern: str
    color: str
    seed: int
    density: int
    motif_scale: int
    layout_mask: str | None = None
    invert_mask: bool = False
    lettering: BorderText | None = None


def lettering_font(lettering, font_size):
    face = installed_fonts().get(lettering.family)
    try:
        if face is not None:
            return face.load(font_size)
    except OSError:
        pass
    return ImageFont.load_default(size=font_size)


def paint_lettering(image, lettering, inset=0, band=0, shape=None, *, wrap=False):
    x, y, font_size, angle = lettering.placement(image.size, inset, band, shape)
    font = lettering_font(lettering, font_size)
    if lettering.advanced or wrap:
        for letter, gx, gy, rotation, stretch in lettering.glyphs(font, image.size, inset, band, shape):
            if not letter.isspace():
                rotated_text(image, letter, lettering.color, font, gx, gy, rotation, stretch, wrap=wrap)
        return
    if angle is None:
        ImageDraw.Draw(image).text((x, y), lettering.value, fill=lettering.color, font=font, anchor="ms")
        return
    rotated_text(image, lettering.value, lettering.color, font, x, y, angle)


def rotated_text(image, text, color, font, x, y, angle, stretch=1, *, wrap=False):
    left, top, right, bottom = font.getbbox(text, anchor="mm")
    half_width, half_height = max(abs(left), abs(right)) + 2, max(abs(top), abs(bottom)) + 2
    layer = Image.new("RGBA", (2 * half_width, 2 * half_height))
    ImageDraw.Draw(layer).text((half_width, half_height), text, fill=color, font=font, anchor="mm")
    if stretch != 1:
        layer = layer.resize((max(1, round(layer.width * stretch)), layer.height), Image.Resampling.LANCZOS)
    rotated = layer.rotate(-angle, Image.Resampling.BICUBIC, expand=True)
    left, top = round(x - rotated.width / 2), round(y - rotated.height / 2)
    if wrap:
        stamp_wrapped(image, rotated, left, top)
    else:
        image.alpha_composite(rotated, (left, top))


def frame_lettering(border, size, inset, band, outline):
    text = border.lettering
    lettering = Image.new("RGBA", size)
    paint_lettering(lettering, text, inset, band, border.shape)
    if text.position in FRAME_ANCHORS:
        lettering = cutout_mask(lettering, outline)
    return lettering


def lettering_fade(lettering, radius, strength):
    alpha = lettering.getchannel("A")
    box = alpha.getbbox()
    if box is None or not strength:
        return None
    left, top, right, bottom = box
    box = (max(0, left - radius), max(0, top - radius),
           min(lettering.width, right + radius), min(lettering.height, bottom + radius))
    distance = cv2.distanceTransform((np.asarray(alpha.crop(box)) < 48).astype(np.uint8), cv2.DIST_L2, 3)
    falloff = np.clip(1 - distance / radius, 0, 1)
    opacity = np.rint(falloff * falloff * (3 - 2 * falloff) * (255 * strength / 100)).astype(np.uint8)
    return box, Image.fromarray(opacity)


def render_design(settings, artwork, size=None, *, layout=None, mask=None, layer=None):
    size = size or settings.size
    if isinstance(settings, Tile):
        if layer == "Lettering":
            text = Image.new("RGBA", size)
            paint_lettering(text, settings.lettering, wrap=settings.layout_mask is None)
            return text
        if settings.layout_mask is not None:
            if mask is None:
                if layout is None:
                    raise ValueError("Import a layout SVG to place the pattern.")
                mask = layout_mask(layout, size, settings.layout_mask, settings.invert_mask)
            design = pattern_in_mask(mask, settings.pattern, settings.color, settings.seed, settings.density,
                                     settings.motif_scale, artwork)
            if settings.lettering is not None and layer != "Pattern":
                paint_lettering(design, settings.lettering)
            return design
        design = design_tile(size, settings.pattern, settings.color, settings.seed,
                             settings.density, settings.motif_scale, artwork)
        if settings.lettering is not None and layer != "Pattern":
            paint_lettering(design, settings.lettering, wrap=True)
        return design
    border = render_border(settings, size)
    background = settings.background
    if artwork is None and background is None and settings.lettering is None:
        return border
    scale = min(size[0] / settings.size[0], size[1] / settings.size[1])
    inset = min(round(settings.inset * scale), (min(size) - 2) // 2)
    inner = tuple(edge - 2 * inset for edge in size)
    outline = perimeter(settings.shape, inner, 0) + inset
    if background is None:
        design = (ImageOps.fit(artwork, size, Image.Resampling.LANCZOS)
                  if artwork is not None else Image.new("RGBA", size))
    else:
        backing = Image.new("RGBA", size, background.color)
        if background.style != "Solid color":
            pattern = design_tile(size, background.style, background.motif_color, 1, background.density, 96)
            backing.alpha_composite(pattern)
        if artwork is not None:
            bounds = tuple(max(1, round(edge * background.image_scale / 100)) for edge in inner)
            fitted = ImageOps.contain(artwork, bounds, Image.Resampling.LANCZOS)
            design = Image.new("RGBA", size)
            design.alpha_composite(fitted, ((size[0] - fitted.width) // 2, (size[1] - fitted.height) // 2))
        else:
            design = Image.new("RGBA", size)
        band = max(1, round(settings.width * scale))
        # Keep the fill behind the frame and out of the center of the design.
        silhouette = cutout_mask(Image.new("RGBA", size, "white"), outline).getchannel("A")
        padded = np.pad((np.asarray(silhouette) > 0).astype(np.uint8), 1)
        distance = cv2.distanceTransform(padded, cv2.DIST_L2, 3)[1:-1, 1:-1]
        backing.putalpha(Image.fromarray(np.where((distance > 0) & (distance <= band), 255, 0).astype(np.uint8)))
        backing.alpha_composite(design)
        design = backing
    design = cutout_mask(design, outline)
    if layer == "Design / backing":
        return design
    if settings.lettering is not None:
        band = max(1, round(settings.width * scale))
        lettering = frame_lettering(settings, size, inset, band, outline)
        if layer == "Lettering":
            return lettering
        if settings.lettering.frame_fade:
            _, _, pixels, _ = settings.lettering.placement(size, inset, band, settings.shape)
            fade = lettering_fade(lettering, max(2, round(pixels * .45)), settings.lettering.frame_fade)
            if fade is not None:
                box, opacity = fade
                alpha = border.getchannel("A")
                alpha.paste(ImageChops.multiply(alpha.crop(box), ImageOps.invert(opacity)), box)
                border.putalpha(alpha)
        if layer == "Frame":
            return border
        design.alpha_composite(border)
        design.alpha_composite(lettering)
    else:
        if layer == "Frame":
            return border
        design.alpha_composite(border)
    return design


def render_border(border, size=None):
    width, height = size or border.size
    scale = min(width / border.size[0], height / border.size[1])
    band = max(1, round(border.width * scale))
    inset = min(round(border.inset * scale), max(0, (min(width, height) - band - 2) // 2))
    oversample = 3 if width * height <= 900_000 else (2 if width * height <= 6_000_000 else 1)
    inner = Image.new("L", ((width - 2 * inset) * oversample, (height - 2 * inset) * oversample))
    draw_border(inner, border.shape, band * oversample, 255, border.style, vector=False)
    if oversample > 1:
        inner = inner.resize((width - 2 * inset, height - 2 * inset), Image.Resampling.LANCZOS)
    mask = Image.new("L", (width, height))
    mask.paste(inner, (inset, inset))
    color = np.array(ImageColor.getrgb(border.color), dtype=np.float32)
    if border.shade == "Flat":
        result = Image.new("RGBA", mask.size, border.color)
    else:
        light = lighting(border.shade, mask, band)
        dark = color * .28
        bright = color * .62 + 255 * .38
        channels = tuple(Image.fromarray(np.broadcast_to(
            np.clip(low + light * (high - low), 0, 255).astype(np.uint8), (height, width),
        )) for low, high in zip(dark, bright))
        return Image.merge("RGBA", (*channels, mask))
    result.putalpha(mask)
    return result


def lighting(shade, mask, band):
    width, height = mask.size
    x = np.linspace(0, 1, width, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    if shade == "Soft vertical":
        return .93 - .57 * y
    if shade == "Soft horizontal":
        return .93 - .57 * x
    if shade == "Diagonal":
        return .93 - .54 * (x + y) / 2
    if shade in ("Center glow", "Edge glow"):
        radius = np.minimum(1, np.hypot(x - .5, y - .5) * 1.42)
        return .3 + .65 * (radius if shade == "Edge glow" else 1 - radius)
    if shade == "Two-tone":
        return np.where(y < .5, .93, .36).astype(np.float32)
    if shade in ("Satin", "Polished metal", "Brushed metal"):
        if shade == "Satin":
            return .57 + .27 * np.cos((y - .25) * np.pi * 2)
        reflected = np.interp(y.ravel(), (0, .22, .42, .49, .68, 1),
                              (.5, .96, .57, .24, .88, .46)).astype(np.float32)[:, None]
        if shade == "Brushed metal":
            grain = np.random.default_rng(28).normal(0, .065, y.shape).astype(np.float32)
            return np.clip(reflected + grain, .08, .98)
        return reflected
    if shade == "Engraving":
        lines = (np.arange(width)[None, :] + np.arange(height)[:, None]) % max(3, band // 4)
        return np.where(lines == 0, .28, .88).astype(np.float32)
    distance = cv2.distanceTransform((np.asarray(mask) >= 128).astype(np.uint8), cv2.DIST_L2, 3)
    dx = cv2.Sobel(distance, cv2.CV_32F, 1, 0, scale=.125)
    dy = cv2.Sobel(distance, cv2.CV_32F, 0, 1, scale=.125)
    relief = .3 * (dx + dy) / np.maximum(1, np.hypot(dx, dy))
    return np.clip(.65 + (relief if shade == "Beveled" else -relief), .18, 1)


def save_border(image, path, background, dpi):
    extension = path.suffix.lower()
    with atomic_output(path) as temporary:
        if extension == ".png":
            image.save(temporary, format="PNG", dpi=(dpi, dpi))
        else:
            matte = Image.new("RGB", image.size, background)
            matte.paste(image, mask=image.getchannel("A"))
            matte.save(temporary, format="JPEG", quality=100, subsampling=0, dpi=(dpi, dpi))


def save_vector_border(border, path):
    inset = border.inset
    size = tuple(edge - inset * 2 for edge in border.size)
    drawing = draw_border(Image.new("L", size), border.shape, border.width, border.color, border.style,
                          paint=False)
    contents = f'<g transform="translate({inset} {inset})">\n{drawing}\n</g>'
    if border.lettering is not None:
        text = border.lettering
        x, y, pixels, angle = text.placement(border.size, inset, border.width, border.shape)
        transform = (f' dominant-baseline="central" transform="rotate({angle:g} {x:g} {y:g})"'
                     if angle is not None else "")
        if text.advanced:
            font = lettering_font(text, pixels)
            body = "\n".join(
                f'<text text-anchor="middle" dominant-baseline="central" '
                f'transform="translate({gx:g} {gy:g}) rotate({rotation:g}) scale({stretch:g} 1)">'
                f'{escape(letter)}</text>'
                for letter, gx, gy, rotation, stretch in text.glyphs(font, border.size, inset, border.width, border.shape)
                if not letter.isspace()
            )
        else:
            body = (f'<text x="{x:g}" y="{y:g}" text-anchor="middle" xml:space="preserve"{transform}>'
                    f'{escape(text.value)}</text>')
        clip = polygon_path(perimeter(border.shape, size, 0) + inset)
        if text.frame_fade:
            outline = perimeter(border.shape, size, 0) + inset
            lettering = frame_lettering(border, border.size, inset, border.width, outline)
            fade = lettering_fade(lettering, max(2, round(pixels * .45)), text.frame_fade)
            if fade is not None:
                (left, top, _, _), opacity = fade
                shadow = Image.new("RGBA", opacity.size, "black")
                shadow.putalpha(opacity)
                data = BytesIO()
                shadow.save(data, format="PNG")
                encoded = b64encode(data.getvalue()).decode("ascii")
                width, height = border.size
                contents = (
                    f'<defs><mask id="frame-text-fade" maskUnits="userSpaceOnUse" x="0" y="0" '
                    f'width="{width}" height="{height}"><rect width="{width}" height="{height}" fill="white"/>'
                    f'<image x="{left}" y="{top}" width="{opacity.width}" height="{opacity.height}" '
                    f'href="data:image/png;base64,{encoded}"/></mask></defs>\n'
                    f'<g mask="url(#frame-text-fade)">{contents}</g>'
                )
        clip_ref = ""
        if text.position in FRAME_ANCHORS:
            clip_ref = ' clip-path="url(#lettering-clip)"'
            contents += f'\n<defs><clipPath id="lettering-clip"><path d="{clip}"/></clipPath></defs>'
        face = installed_fonts().get(text.family)
        family = quoteattr(face.family if face else text.family)
        font_style = f' font-weight="{face.weight}" font-style="{face.slant}"' if face else ""
        contents += (f'\n<g{clip_ref} font-family={family}{font_style} font-size="{pixels}" '
                     f'fill="{text.color}">{body}</g>')
    svg = svg_document(border.size, contents)
    with atomic_output(path) as temporary:
        temporary.write_text(svg, encoding="utf-8")


class BorderStudio:
    def __init__(self, parent, folder, background):
        self.window = tk.Toplevel(parent)
        self.window.title(tr("KWDepthmapStudio · Border Studio"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.folder = Path(folder)
        self.pending = None
        self.saving = False
        self.results = Queue()
        self.artwork = None
        self.layout = None
        self.zoom = 1
        self.zoom_center = None
        self.matte = tk.StringVar(value="White")
        self.controls = []
        self.shape = tk.StringVar(value="Rectangle")
        self.style = tk.StringVar(value="Art Deco")
        self.shade = tk.StringVar(value="Polished metal")
        self.preset = tk.StringVar(value=next(iter(BORDER_SIZES)))
        self.width = tk.StringVar(value="1024")
        self.height = tk.StringVar(value="1024")
        self.band = tk.StringVar(value="64")
        self.inset = tk.StringVar(value="0")
        self.frame_preset = tk.StringVar(value="Choose a design…")
        self.background_style = tk.StringVar(value="None")
        self.background_color = tk.StringVar(value="Onyx")
        self.motif_color = tk.StringVar(value="Brass")
        self.background_density = tk.StringVar(value="6")
        self.artwork_scale = tk.StringVar(value="70")
        self.lettering = tk.StringVar()
        self.font_names = tuple(refresh_installed_fonts()) or ("Arial",)
        self.text_font = tk.StringVar(value="Arial" if "Arial" in self.font_names else self.font_names[0])
        self.text_size = tk.StringVar(value="7")
        self.text_position = tk.StringVar(value="Bottom")
        self.text_color = tk.StringVar(value="Ivory")
        self.follow_outline = tk.BooleanVar()
        self.text_twist = tk.StringVar(value="0")
        self.text_stretch = tk.StringVar(value="100")
        self.text_spacing = tk.StringVar(value="0")
        self.frame_fade = tk.StringVar(value="0")
        self.preview_background = tk.StringVar(value="Light canvas")
        self.text_location = None
        self.drag_text = False
        self.placing_text = False
        self.preview_area = None
        self.palette = tk.StringVar(value="Brass")
        self.dpi = tk.StringVar(value="300")
        self.status = tk.StringVar()
        self.artwork_name = tk.StringVar(value="No imported design")
        self.mode = tk.StringVar(value="Border")
        self.pattern = tk.StringVar(value="Bold florals")
        self.density = tk.StringVar(value="4")
        self.motif_scale = tk.StringVar(value="96")
        self.seed = tk.StringVar(value="1")
        self.repeat = tk.BooleanVar()
        self.layout_name = tk.StringVar(value="No layout uploaded")
        self.layout_mask = tk.StringVar(value=LAYOUT_MASKS[0])
        self.invert_mask = tk.BooleanVar()
        self.show_layout_guide = tk.BooleanVar(value=True)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        main = ttk.Frame(self.window, padding=14)
        main.grid(sticky="nsew")
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)
        fields = ttk.Frame(main, padding=(0, 0, 12, 0))
        fields.grid(row=0, column=0, sticky="nw")
        self.border_controls = [self.choice(fields, 0, "Shape", self.shape, STANDALONE_SHAPES),
                                self.choice(fields, 1, "Pattern", self.style, BORDER_STYLES),
                                self.choice(fields, 2, "Shade / finish", self.shade, SHADES)]
        size = self.choice(fields, 3, "Canvas size", self.preset, tuple(BORDER_SIZES))
        size.bind("<<ComboboxSelected>>", self.change_size)
        self.dimensions = [self.number(fields, 4, "Width (px)", self.width, 64, 8192),
                           self.number(fields, 5, "Height (px)", self.height, 64, 8192)]
        self.border_controls.append(self.number(fields, 6, "Thickness (px)", self.band, 1, 1024))
        self.color_field(fields, 7, "Border / tile color", self.palette)
        self.color_field(fields, 8, "JPG background", self.matte)
        self.choice(fields, 9, "Export DPI", self.dpi, ("72", "150", "300", "600"))
        self.border_controls.append(self.number(fields, 10, "Inset (px)", self.inset, 0, 4096))

        mode = self.choice(fields, 11, "Create", self.mode, ("Border", "Seamless tile", "Pattern in layout"))
        mode.bind("<<ComboboxSelected>>", self.change_mode)
        preset = self.choice(fields, 12, "Frame design", self.frame_preset, tuple(FRAME_PRESETS))
        preset.bind("<<ComboboxSelected>>", self.apply_frame_preset)
        self.border_controls.append(preset)
        self.tiles = ttk.LabelFrame(fields, text=tr("Seamless tile settings"), padding=(6, 3))
        self.choice(self.tiles, 0, "Pattern", self.pattern, TILE_STYLES)
        self.number(self.tiles, 1, "Repeats per side", self.density, 1, 24)
        self.number(self.tiles, 2, "Motif scale (%)", self.motif_scale, 10, 100)
        self.number(self.tiles, 3, "Seed", self.seed, 0, 999999)
        self.repeat_box = ttk.Checkbutton(self.tiles, text=tr("Preview 3 × 3 repeats"), variable=self.repeat,
                                          command=self.reset_view)
        self.repeat_box.grid(row=4, column=0, columnspan=2, sticky="w")
        self.layout_tools = ttk.Frame(main)
        self.background_tools = ttk.LabelFrame(main, text=tr("Background behind artwork"), padding=(7, 2))
        self.background_tools.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.background_picker = self.choice(self.background_tools, 0, "Background", self.background_style,
                                             BACKGROUND_STYLES)
        self.background_picker.bind("<<ComboboxSelected>>", self.update_background_controls)
        self.background_fields = [
            self.color_field(self.background_tools, 1, "Base color", self.background_color),
            self.color_field(self.background_tools, 1, "Motif color", self.motif_color, column=2),
            self.number(self.background_tools, 0, "Motif density", self.background_density, 1, 24, column=2),
            self.number(self.background_tools, 0, "Image size (%)", self.artwork_scale, 10, 100, column=4),
        ]
        self.text_tools = ttk.LabelFrame(main, text=tr("Text on design"), padding=(7, 2))
        self.text_tools.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        entry = ttk.Entry(self.text_tools, textvariable=self.lettering, width=30)
        entry.grid(row=0, column=0, columnspan=4, sticky="ew", padx=(0, 8), pady=3)
        self.controls.append(entry)
        self.font_picker = self.choice(self.text_tools, 1, "Font", self.text_font, self.font_names)
        self.font_picker.configure(state="normal", postcommand=self.filter_fonts)
        self.font_picker.bind("<Return>", self.select_matching_font)
        self.text_position_box = self.choice(
            self.text_tools, 0, "Position", self.text_position, tuple(TEXT_POSITIONS), column=4,
        )
        self.text_position_box.bind("<<ComboboxSelected>>", self.reset_text_position)
        self.number(self.text_tools, 1, "Size (%)", self.text_size, 1, 25, column=2)
        self.color_field(self.text_tools, 1, "Text color", self.text_color, column=4)
        follow = ttk.Checkbutton(self.text_tools, text=tr("Follow outline"), variable=self.follow_outline,
                                 command=self.enable_outline)
        follow.grid(row=2, column=0, columnspan=2, sticky="w")
        self.controls.append(follow)
        self.follow_box = follow
        self.number(self.text_tools, 2, "Twist (°)", self.text_twist, -180, 180, column=2)
        self.number(self.text_tools, 2, "Stretch (%)", self.text_stretch, 50, 200, column=4)
        self.number(self.text_tools, 3, "Letter spacing (%)", self.text_spacing, 0, 100)
        place_text = ttk.Button(self.text_tools, text=tr("Place text…"), command=self.begin_place_text)
        place_text.grid(row=3, column=2, columnspan=2, sticky="w", padx=(0, 8), pady=3)
        self.controls.append(place_text)
        self.frame_fade_box = self.number(self.text_tools, 3, "Frame fade (%)", self.frame_fade, 0, 100, column=4)
        layout_button = ttk.Button(self.layout_tools, text=tr("Upload layout SVG…"), command=self.import_layout)
        layout_button.pack(side="left", padx=(0, 5))
        self.controls.append(layout_button)
        ttk.Label(self.layout_tools, textvariable=self.layout_name, width=21).pack(side="left")
        picker = ttk.Combobox(self.layout_tools, textvariable=self.layout_mask, values=LAYOUT_MASKS,
                              width=22, state="readonly")
        picker.pack(side="left", padx=5)
        self.controls.append(picker)
        invert = ttk.Checkbutton(self.layout_tools, text=tr("Invert layout"), variable=self.invert_mask)
        invert.pack(side="left")
        self.controls.append(invert)
        ttk.Checkbutton(self.layout_tools, text=tr("Show layout guide"), variable=self.show_layout_guide,
                        command=self.schedule).pack(side="left", padx=(8, 0))
        self.canvas = tk.Canvas(main, width=490, height=425, background=background, highlightthickness=0)
        self.canvas.grid(row=0, column=1, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _event: self.schedule())
        self.canvas.bind("<MouseWheel>", lambda event: self.zoom_by(1.25 ** (event.delta / 120)))
        self.canvas.bind("<ButtonPress-1>", self.start_drag)
        self.canvas.bind("<B1-Motion>", self.move_drag)
        self.canvas.bind("<ButtonRelease-1>", self.stop_drag)
        actions = ttk.Frame(main)
        actions.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(9, 0))
        self.save_buttons = []
        for extension, label in ((".png", "Save PNG…"), (".jpg", "Save JPG…"), (".svg", "Save flat SVG…")):
            button = ttk.Button(actions, text=tr(label), command=lambda extension=extension: self.save(extension))
            button.pack(side="left", padx=(0, 6))
            self.save_buttons.append(button)
        ttk.Label(actions, textvariable=self.status, wraplength=380).pack(side="left")
        theme_selector(actions)
        fullscreen_button(self.window, actions).pack(side="right")
        design_tools = ttk.Frame(main)
        design_tools.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        for label, command in (("Import image / SVG…", self.import_artwork), ("Clear design", self.clear_artwork),
                               ("Randomize", self.randomize), ("Raised layers…", self.open_layers)):
            button = ttk.Button(design_tools, text=tr(label), command=command)
            button.pack(side="left", padx=(0, 5))
            self.controls.append(button)
        ttk.Label(design_tools, textvariable=self.artwork_name, width=22).pack(side="left", padx=(0, 7))
        for label, command in (("Fit", self.reset_view), ("−", lambda: self.zoom_by(.8)),
                               ("+", lambda: self.zoom_by(1.25))):
            ttk.Button(design_tools, text=tr(label), width=3, command=command).pack(side="left", padx=2)
        self.zoom_label = tk.StringVar(value="Fit")
        ttk.Label(design_tools, textvariable=self.zoom_label).pack(side="left", padx=6)
        ttk.Combobox(design_tools, textvariable=self.preview_background,
                     values=("Light canvas", "Dark canvas", "Checkerboard"), width=12,
                     state="readonly").pack(side="right")
        for variable in (self.shape, self.style, self.shade, self.width, self.height, self.band, self.inset,
                         self.pattern, self.density, self.motif_scale, self.seed, self.layout_mask,
                         self.invert_mask, self.background_style, self.background_color, self.motif_color,
                         self.background_density, self.artwork_scale, self.lettering, self.text_font, self.palette,
                         self.text_size, self.text_position, self.text_color, self.preview_background,
                         self.follow_outline, self.text_twist, self.text_stretch, self.text_spacing, self.frame_fade):
            variable.trace_add("write", lambda *_args: self.schedule())
        self.change_size()
        self.update_background_controls()
        self.window.grab_set()

    def choice(self, parent, row, label, variable, values, column=0):
        ttk.Label(parent, text=tr(label)).grid(row=row, column=column, sticky="w", padx=(0, 8), pady=3)
        box = ttk.Combobox(parent, textvariable=variable, values=values, width=22, state="readonly")
        box.grid(row=row, column=column + 1, sticky="ew", padx=(0, 8), pady=3)
        self.controls.append(box)
        return box

    def number(self, parent, row, label, variable, low, high, column=0):
        ttk.Label(parent, text=tr(label)).grid(row=row, column=column, sticky="w", padx=(0, 8), pady=3)
        box = ttk.Spinbox(parent, textvariable=variable, from_=low, to=high, width=8)
        box.grid(row=row, column=column + 1, sticky="w", padx=(0, 8), pady=3)
        self.controls.append(box)
        return box

    def change_size(self, _event=None):
        size = BORDER_SIZES[self.preset.get()]
        if size:
            for variable, value in zip((self.width, self.height), size):
                if variable.get() != str(value):
                    variable.set(str(value))
        for widget in self.dimensions:
            widget.state(["disabled" if size or self.saving else "!disabled"])

    def color_field(self, parent, row, label, variable, column=0):
        ttk.Label(parent, text=tr(label)).grid(row=row, column=column, sticky="w", padx=(0, 8), pady=3)
        picker = ColorPicker(parent, variable, PALETTES, label)
        picker.grid(row=row, column=column + 1, sticky="ew", padx=(0, 8), pady=3)
        self.controls.append(picker)
        return picker

    def change_mode(self, _event=None):
        mode = self.mode.get()
        self.follow_box.state(["!disabled" if mode == "Border" else "disabled"])
        self.frame_fade_box.state(["!disabled" if mode == "Border" else "disabled"])
        positions = tuple(position for position in TEXT_POSITIONS if mode == "Border" or position not in FRAME_ANCHORS)
        self.text_position_box.configure(values=positions)
        if self.text_position.get() not in positions:
            self.text_position.set("Bottom")
            self.text_location = None
        tiled = mode != "Border"
        if tiled:
            self.tiles.grid(row=13, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        else:
            self.tiles.grid_remove()
        if mode == "Pattern in layout":
            self.layout_tools.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        else:
            self.layout_tools.grid_remove()
        self.repeat_box.state(["!disabled" if mode == "Seamless tile" else "disabled"])
        for widget in self.border_controls:
            widget.state(["disabled" if tiled or self.saving else "!disabled"])
        if tiled:
            self.background_tools.grid_remove()
        else:
            self.background_tools.grid()
        self.placing_text = False
        self.canvas.configure(cursor="")
        self.update_background_controls()
        self.reset_view()

    def update_background_controls(self, _event=None):
        style = self.background_style.get()
        for index, widget in enumerate(self.background_fields):
            unavailable = style == "None" or (style == "Solid color" and index in (1, 2))
            widget.state(["disabled" if unavailable or self.saving else "!disabled"])

    def import_artwork(self):
        selected = filedialog.askopenfilename(
            parent=self.window, initialdir=str(self.folder),
            filetypes=[("Image or vector", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.svg *.svgz")],
        )
        if not selected:
            return
        try:
            self.artwork = load_design(selected)
        except Exception as error:
            messagebox.showerror("Import design", str(error), parent=self.window)
            return
        self.artwork_name.set(Path(selected).name)
        self.schedule()

    def clear_artwork(self):
        self.artwork = None
        self.artwork_name.set("No imported design")
        self.schedule()

    def import_layout(self):
        selected = filedialog.askopenfilename(parent=self.window, initialdir=str(self.folder),
                                              filetypes=[("SVG layout", "*.svg *.svgz")])
        if not selected:
            return
        try:
            if Path(selected).suffix.lower() not in (".svg", ".svgz"):
                raise ValueError("Choose an SVG layout.")
            self.layout = load_design(selected)
        except Exception as error:
            messagebox.showerror("Import layout", str(error), parent=self.window)
            return
        self.layout_name.set(Path(selected).name)
        self.show_layout_guide.set(True)
        self.schedule()

    def randomize(self):
        self.palette.set(choice(tuple(PALETTES)))
        if self.mode.get() != "Border":
            self.pattern.set(choice(TILE_STYLES))
            self.density.set(str(randint(2, 10)))
            self.motif_scale.set(str(randint(72, 100)))
            self.seed.set(str(randint(0, 999999)))
        else:
            self.shape.set(choice(STANDALONE_SHAPES))
            self.style.set(choice(BORDER_STYLES))
            self.shade.set(choice(SHADES))
            try:
                side = min(int(self.width.get()), int(self.height.get()))
                limit = min(1024, (side - 2 * int(self.inset.get())) // 3)
            except ValueError:
                return
            if limit >= 1:
                self.band.set(str(randint(max(1, limit // 12), max(1, limit // 2))))

    def apply_frame_preset(self, _event=None):
        shape, style, color, shade, ratio = FRAME_PRESETS[self.frame_preset.get()]
        self.shape.set(shape)
        self.style.set(style)
        self.palette.set(color)
        self.shade.set(shade)
        try:
            side = min(int(self.width.get()), int(self.height.get()))
        except ValueError:
            return
        self.inset.set(str(max(0, min(4096, round(side * .025)))))
        self.band.set(str(max(1, min(1024, round(side * ratio)))))

    def zoom_by(self, factor):
        region = self.canvas.cget("scrollregion").split()
        if region:
            width, height = map(float, region[-2:])
            self.zoom_center = (self.canvas.canvasx(self.canvas.winfo_width() / 2) / width,
                                self.canvas.canvasy(self.canvas.winfo_height() / 2) / height)
        self.zoom = max(.5, min(6, self.zoom * factor))
        self.schedule()
        return "break"

    def reset_view(self):
        self.zoom = 1
        self.zoom_center = None
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.schedule()

    def settings(self):
        try:
            width, height = map(int, (self.width.get(), self.height.get()))
        except ValueError:
            raise ValueError("Enter whole numbers for width and height.") from None
        if not (64 <= width <= 8192 and 64 <= height <= 8192 and width * height <= 24_000_000):
            raise ValueError("Use 64–8192 px per side, up to 24 megapixels.")
        if self.mode.get() != "Border":
            layout_mode = self.mode.get() == "Pattern in layout"
            if layout_mode and self.layout is None:
                raise ValueError("Upload a layout SVG to place the pattern.")
            try:
                seed, density, motif_scale = map(int, (self.seed.get(), self.density.get(), self.motif_scale.get()))
                if not (0 <= seed <= 999999 and 1 <= density <= 24 and 10 <= motif_scale <= 100):
                    raise ValueError
            except ValueError:
                raise ValueError("Use a seed of 0–999999, 1–24 repeats, and a motif scale of 10–100%.") from None
            return Tile((width, height), self.pattern.get(), color_value(self.palette.get(), PALETTES), seed, density, motif_scale,
                        self.layout_mask.get() if layout_mode else None, self.invert_mask.get(),
                         self.text_settings())
        try:
            band, inset = map(int, (self.band.get(), self.inset.get()))
        except ValueError:
            raise ValueError("Enter whole numbers for thickness and inset.") from None
        if not 0 <= inset <= min(4096, (min(width, height) - 3) // 2):
            raise ValueError("Inset must leave room for the frame on the canvas.")
        if not 1 <= band <= min(1024, (min(width, height) - 2 * inset) // 3):
            raise ValueError("Thickness must be 1–1024 px and at most one third of the space inside the inset.")
        background = None
        style = self.background_style.get()
        if style != "None":
            try:
                density = 6 if style == "Solid color" else int(self.background_density.get())
                image_scale = int(self.artwork_scale.get())
                if not 1 <= density <= 24 or not 10 <= image_scale <= 100:
                    raise ValueError
            except ValueError:
                raise ValueError("Use 1–24 for motif density and 10–100% for image size.") from None
            base_color = color_value(self.background_color.get(), PALETTES)
            motif_color = base_color if style == "Solid color" else color_value(self.motif_color.get(), PALETTES)
            background = PatternBackground(style, base_color, motif_color, density, image_scale)
        return Border(self.shape.get(), self.style.get(), (width, height), band, color_value(self.palette.get(), PALETTES), self.shade.get(),
                      inset, background, self.text_settings())

    def text_settings(self):
        value = self.lettering.get().strip()
        if not value:
            return None
        family = self.text_font.get().strip()
        if family not in self.font_names:
            raise ValueError("Choose an installed font from the list.")
        try:
            text_size = int(self.text_size.get())
            if not (1 <= text_size <= 25 and len(value) <= 160 and value.isprintable()):
                raise ValueError
        except ValueError:
            raise ValueError("Use one line up to 160 characters and a text size of 1–25%.") from None
        try:
            twist, stretch, spacing = map(int, (self.text_twist.get(), self.text_stretch.get(),
                                                self.text_spacing.get()))
            if not (-180 <= twist <= 180 and 50 <= stretch <= 200 and 0 <= spacing <= 100):
                raise ValueError
        except ValueError:
            raise ValueError("Use −180–180° twist, 50–200% stretch, and 0–100% letter spacing.") from None
        follow = self.mode.get() == "Border" and self.follow_outline.get()
        try:
            fade = int(self.frame_fade.get()) if self.mode.get() == "Border" else 0
            if not 0 <= fade <= 100:
                raise ValueError
        except ValueError:
            raise ValueError("Use 0–100% for frame fade.") from None
        return BorderText(value, family, text_size, color_value(self.text_color.get(), PALETTES),
                          self.text_position.get(), self.text_location, follow, twist, stretch, spacing, fade)

    def matching_fonts(self):
        search = self.text_font.get().strip().casefold()
        return tuple(name for name in self.font_names if search in name.casefold())

    def filter_fonts(self):
        self.font_names = tuple(refresh_installed_fonts()) or ("Arial",)
        names = self.font_names if self.text_font.get() in self.font_names else self.matching_fonts()
        self.font_picker.configure(values=names or self.font_names)

    def select_matching_font(self, _event):
        matches = self.matching_fonts()
        if matches and self.text_font.get() not in self.font_names:
            self.text_font.set(matches[0])
        return "break"

    def enable_outline(self):
        if self.follow_outline.get() and self.text_position.get() not in FRAME_ANCHORS:
            self.text_position.set("On frame · top")
            self.reset_text_position()

    def reset_text_position(self, _event=None):
        if self.text_position.get() not in FRAME_ANCHORS:
            self.follow_outline.set(False)
        self.text_location = None
        self.schedule()

    def start_drag(self, event):
        if self.placing_text:
            self.placing_text = False
            self.canvas.configure(cursor="")
            self.drag_text = True
            self.move_drag(event)
            return
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        self.drag_text = any("text-position" in self.canvas.gettags(item)
                             for item in self.canvas.find_overlapping(x, y, x, y))
        if not self.drag_text:
            self.canvas.scan_mark(event.x, event.y)

    def begin_place_text(self):
        if not self.lettering.get().strip():
            self.status.set("Type your text first, then choose Place text.")
            return
        self.placing_text = True
        self.canvas.configure(cursor="crosshair")
        self.status.set("Click a spot on the preview to place the text.")

    def move_drag(self, event):
        if self.drag_text and self.preview_area:
            left, top, width, height, inset, repeats = self.preview_area
            x = (self.canvas.canvasx(event.x) - left - inset) / max(1, width - 2 * inset)
            y = (self.canvas.canvasy(event.y) - top - inset) / max(1, height - 2 * inset)
            self.text_location = ((x % 1, y % 1) if repeats > 1 else
                                  (max(0, min(x, 1)), max(0, min(y, 1))))
            if self.pending is None:
                self.pending = self.window.after(40, self.preview)
        else:
            self.canvas.scan_dragto(event.x, event.y, gain=1)

    def stop_drag(self, _event):
        self.drag_text = False

    def schedule(self):
        if self.pending is not None:
            self.window.after_cancel(self.pending)
        self.pending = self.window.after(90, self.preview)

    def preview(self):
        self.pending = None
        try:
            border = self.settings()
        except ValueError as error:
            self.canvas.delete("all")
            if not self.saving:
                self.status.set(str(error))
            return
        width, height = border.size
        repeats = 3 if isinstance(border, Tile) and border.layout_mask is None and self.repeat.get() else 1
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        fit = min(max(1, cw - 18) / width, max(1, ch - 18) / height) / repeats
        scale = min(fit * self.zoom, 1700 / (repeats * max(width, height)))
        size = max(4, round(width * scale)), max(4, round(height * scale))
        mask = None
        if isinstance(border, Tile) and border.layout_mask is not None:
            mask = layout_mask(self.layout, size, border.layout_mask, border.invert_mask)
        frame = render_design(border, self.artwork, size, mask=mask)
        total = size[0] * repeats, size[1] * repeats
        preview_background = self.preview_background.get()
        if preview_background == "Checkerboard":
            tiles = (np.arange(total[0])[None, :] // 12 + np.arange(total[1])[:, None] // 12) % 2
            checker = Image.fromarray(np.where(tiles, 193, 232).astype(np.uint8)).convert("RGB")
        else:
            checker = Image.new("RGB", total, "#171a21" if preview_background == "Dark canvas" else "#f7fafc")
        alpha = frame.getchannel("A")
        for y in range(repeats):
            for x in range(repeats):
                checker.paste(frame, (x * size[0], y * size[1]), alpha)
        if mask is not None and self.show_layout_guide.get():
            guide = mask_guide(mask) if mask.getbbox() else layout_guide(self.layout, size)
            checker.paste("#19d8f8", (0, 0, *size), guide)
        self.photo = ImageTk.PhotoImage(checker)
        self.canvas.delete("all")
        extent = max(cw, total[0] + 18), max(ch, total[1] + 18)
        self.canvas.configure(scrollregion=(0, 0, *extent))
        self.canvas.create_image(extent[0] // 2, extent[1] // 2, image=self.photo)
        self.preview_area = None
        if border.lettering is not None:
            left, top = extent[0] // 2 - total[0] // 2, extent[1] // 2 - total[1] // 2
            left += size[0] * (repeats // 2)
            top += size[1] * (repeats // 2)
            inset = min(round(border.inset * scale), (min(size) - 2) // 2) if isinstance(border, Border) else 0
            self.preview_area = left, top, *size, inset, repeats
            band = max(1, round(border.width * scale)) if isinstance(border, Border) else 0
            shape = border.shape if isinstance(border, Border) else None
            x, y, _, _ = border.lettering.placement(size, inset, band, shape)
            x, y = left + x, top + y
            self.canvas.create_oval(x - 7, y - 7, x + 7, y + 7, fill="#095c79", outline="#ffffff",
                                    tags="text-position")
            self.canvas.create_line(x - 4, y, x + 4, y, fill="#ffffff", tags="text-position")
            self.canvas.create_line(x, y - 4, x, y + 4, fill="#ffffff", tags="text-position")
        if self.zoom_center is not None:
            x, y = self.zoom_center
            self.canvas.xview_moveto(x - cw / (2 * extent[0]))
            self.canvas.yview_moveto(y - ch / (2 * extent[1]))
            self.zoom_center = None
        self.zoom_label.set("Fit" if self.zoom == 1 else f"{scale / fit:.0%} of fit")
        if not self.saving:
            description = border.pattern if isinstance(border, Tile) else border.shade
            if self.placing_text:
                self.status.set("Click a spot on the preview to place the text.")
            elif isinstance(border, Tile) and border.layout_mask is not None and not alpha.getbbox():
                self.status.set("No pattern visible inside the layout. Check for an open outline or try another mask.")
            else:
                hint = " · Drag + to move text" if border.lettering is not None else ""
                self.status.set(f"{width:,} × {height:,} px · {description}{hint}")

    def open_layers(self):
        from layer_relief import LayerReliefWindow
        try:
            settings = self.settings()
        except ValueError as error:
            messagebox.showerror("Raised layers", str(error), parent=self.window)
            return
        names = ["Pattern"] if isinstance(settings, Tile) else ["Frame"]
        if isinstance(settings, Border) and (self.artwork is not None or settings.background is not None):
            names.append("Design / backing")
        if settings.lettering is not None:
            names.append("Lettering")
        def render(layer=None):
            return render_design(settings, self.artwork, layout=self.layout, layer=layer)
        LayerReliefWindow(self.window, settings.size, names, lambda name: render(name).getchannel("A"),
                          render, self.folder)

    def save(self, extension):
        if self.saving:
            return
        try:
            border = self.settings()
            matte = color_value(self.matte.get(), PALETTES) if extension == ".jpg" else "#ffffff"
        except ValueError as error:
            messagebox.showerror(tr("Border Studio"), str(error), parent=self.window)
            return
        if extension == ".svg" and (
            not isinstance(border, Border) or self.artwork is not None or border.background is not None
        ):
            messagebox.showinfo("Flat SVG", "SVG exports the standalone border. Use PNG or JPG to keep background "
                                "fills or imported artwork.", parent=self.window)
            return
        if extension == ".svg" and border.shade != "Flat" and not messagebox.askyesno(
            "Save flat SVG", "Export the vector pattern in a flat color? Save PNG or JPG to keep the finish.",
            parent=self.window,
        ):
            return
        filetypes = {".png": [("PNG image", "*.png")], ".jpg": [("JPEG image", "*.jpg *.jpeg")],
                     ".svg": [("SVG vector", "*.svg")]}
        chosen = filedialog.asksaveasfilename(parent=self.window, initialdir=str(self.folder),
                                              initialfile="border" + extension, defaultextension=extension,
                                              filetypes=filetypes[extension])
        if not chosen:
            return
        path = Path(chosen)
        allowed = {".jpg", ".jpeg"} if extension == ".jpg" else {extension}
        if path.suffix.lower() not in allowed:
            messagebox.showerror(tr("Border Studio"), f"Choose a {extension} file.", parent=self.window)
            return
        self.saving = True
        for widget in (*self.controls, *self.save_buttons):
            widget.state(["disabled"])
        self.status.set("Rendering full-resolution border…")
        Thread(target=self.write, args=(border, self.artwork, self.layout, path, matte, int(self.dpi.get())),
               daemon=True).start()
        self.window.after(75, self.check)

    def write(self, border, artwork, layout, path, matte, dpi):
        try:
            if path.suffix.lower() == ".svg":
                save_vector_border(border, path)
            else:
                save_border(render_design(border, artwork, layout=layout), path, matte, dpi)
            self.results.put((path, None))
        except Exception as error:
            self.results.put((None, str(error) or type(error).__name__))

    def check(self):
        try:
            path, error = self.results.get_nowait()
        except Empty:
            self.window.after(75, self.check)
            return
        self.saving = False
        for widget in (*self.controls, *self.save_buttons):
            widget.state(["!disabled"])
        self.change_size()
        for widget in self.border_controls:
            widget.state(["disabled" if self.mode.get() != "Border" else "!disabled"])
        self.follow_box.state(["!disabled" if self.mode.get() == "Border" else "disabled"])
        self.frame_fade_box.state(["!disabled" if self.mode.get() == "Border" else "disabled"])
        self.update_background_controls()
        if error:
            self.status.set("Export failed.")
            messagebox.showerror(tr("Border Studio"), error, parent=self.window)
        else:
            self.folder = path.parent
            self.status.set(f"Saved {path.name}.")

    def close(self):
        if self.saving:
            self.window.bell()
        else:
            if self.pending is not None:
                self.window.after_cancel(self.pending)
            self.window.destroy()
