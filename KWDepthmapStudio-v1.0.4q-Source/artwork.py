# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import base64
from hashlib import sha256
from io import BytesIO
import math
from random import Random
from secrets import token_hex

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
import requests

from artwork_border import ArtFrame, cutout_mask, draw_border, perimeter, polygon_path
from depth_output import atomic_output, contour_paths
from image_models import GEMINI_MODELS, OPENAI_MODELS, native_openai_size


MANDALA_STYLES = ("Floral mandala", "Geometric mandala", "Engraving mandala")
CURVE_STYLES = ("Guilloché rosette", "Harmonic rings", "Wave medallion")
LOCAL_STYLES = (
    "Rosette", "Geometric mosaic", "Layered landscape", "Engraving pattern",
    "Sunburst", "Art Deco fan", *MANDALA_STYLES, *CURVE_STYLES, "Blank canvas",
)
AI_STYLES = {
    "Vector illustration": "flat vector-like design, bold shapes, a limited palette and clean edges",
    "Engraving": "black and white engraving, clean linework, distinct contours and minimal gradients",
    "Slate engraving": (
        "laser-engraved dark slate artwork, with pale engraved marks on a uniform charcoal-black "
        "background, strong silhouettes, fine stippling and restrained hatching, clear midtones, "
        "and no glossy reflections or stone texture over the subject"
    ),
    "Silhouette": "solid black silhouette on a white background, with a clear outer contour",
    "Watercolor": "hand-painted watercolor with soft pigment washes",
    "Realistic": "realistic photography with natural texture and lighting",
    "3D illustration": "sculpted 3D illustration with crisp forms and studio lighting",
    "Pencil sketch": "a graphite pencil drawing, expressive outlines and deliberate shading",
    "Ink line art": "clean black ink outlines on white, high contrast and no background clutter",
    "Woodcut": "a black-and-white woodcut print with bold carved marks and controlled hatching",
    "Bas-relief": "a shallow sculpted bas-relief, front view, broad readable forms and even lighting",
    "Art Nouveau": "an ornate Art Nouveau illustration with flowing botanical linework",
    "Art Deco": "an Art Deco poster with geometric ornament and a restrained color palette",
    "Comic book": "bold comic-book inks, expressive shapes and vivid flat colors",
    "Pixel art": "deliberate pixel art with a small palette and crisp pixel edges",
    "Paper cut": "layered paper cutouts with crisp boundaries and subtle shadows",
    "Oil painting": "an oil painting with rich brushwork and dramatic lighting",
    "Vintage poster": "a vintage screen-printed poster with limited colors and bold composition",
    "Metal medallion": "a centered front view of a cast metal medallion, with clear raised details",
    "Wildlife photography": "a natural wildlife photograph with realistic anatomy and an uncluttered habitat",
    "Pet portrait": "an expressive studio pet portrait with detailed fur and a simple backdrop",
    "Animal field guide": "a natural-history field guide illustration with clear species markings and a plain background",
    "Animal storybook": "a warm storybook illustration with expressive animal characters and textured shapes",
    "Studio portrait": "a studio portrait with natural features, soft directional light and a clean background",
    "Fashion editorial": "a fashion editorial with intentional posing, refined lighting and a clean composition",
    "Character sheet": "clean character-design artwork with one full-body figure per image, consistent proportions and a plain backdrop",
    "Classical bust": "a sculptural portrait bust with clear facial planes and even light, isolated on a plain background",
}
MONO_STYLES = ("Engraving", "Slate engraving", "Silhouette", "Ink line art", "Woodcut", "Pencil sketch")
TRACE_STYLES = {"Black & white": 2, "Three-tone poster": 3, "Limited palette": 8, "Detailed color": 20}
POSE_PRESETS = {
    "General": {
        "Straight on": "Straight-on front view, centered and evenly framed.",
        "Three-quarter view": "Three-quarter view, turned 45 degrees toward the camera.",
        "Side profile": "Side profile, looking left, with a clear silhouette.",
        "Rear view": "Rear view, preserving the subject's proportions and identifying details.",
        "Detail close-up": "Close-up of the main features, keeping them fully in frame.",
    },
    "Animals": {
        "Standing, full body": "Natural standing pose, full body in frame with all feet visible.",
        "Walking in profile": "Walking in profile, full body visible, with a natural gait.",
        "Running or leaping": "Running or leaping mid-motion as appropriate to the species, with a clear silhouette.",
        "Agility hurdle jump": "Dog clearing an agility hurdle, shown from the side, with all four paws and the hurdle in frame.",
        "Agility weave poles": "Dog weaving between agility poles at speed, shown at ground level with the whole body visible.",
        "Agility A-frame climb": "Dog climbing a steep agility A-frame, shown in three-quarter profile with paws in contact with the ramp.",
        "Agility tunnel exit": "Dog running out of an agility tunnel, low front three-quarter view, with the tunnel opening and full body visible.",
        "Frisbee chase": "Dog sprinting across an open field toward a flying disc, with the dog and disc clearly visible in side profile.",
        "Frisbee jump and catch": "Dog leaping to catch a flying disc, frozen at the moment of the catch, with all four paws and the disc in frame.",
        "Frisbee retrieve": "Dog running back toward the handler carrying a flying disc, with a clear front three-quarter view.",
        "Scent tracking": "Animal actively following a scent trail, head low and nose near the ground, walking with focused body language.",
        "Search and find": "Search dog locating a hidden training object and pausing beside it to indicate the find, with both clearly visible.",
        "Full-speed sprint": "Running at full speed in side profile, frozen mid-stride with the full body in frame.",
        "Vertical jump": "Jumping upward, frozen near the peak, with all limbs visible and separated from the background.",
        "Climbing a wall": "Climbing a low wall using a natural, species-appropriate movement, with visible points of contact and the whole body in frame.",
        "Resting": "Resting in a relaxed, species-appropriate pose.",
        "Alert portrait": "Alert head portrait, naturally attentive and looking toward the camera.",
        "Bird perched": "Perched with wings folded, three-quarter view, showing the beak and feet.",
        "Bird in flight": "In flight with wings fully extended and the entire bird in frame.",
        "Fish in profile": "Swimming in side profile, with the fins and tail clearly visible.",
    },
    "People": {
        "Standing, full body": "Relaxed full-body standing pose, facing forward, with hands and feet in frame.",
        "Seated portrait": "Seated in a relaxed, natural pose, facing three-quarter toward the camera.",
        "Head and shoulders": "Head-and-shoulders portrait with a neutral expression, facing the camera.",
        "Walking": "Full-body walking pose with natural arm swing and a clear stride.",
        "Running": "Full-body running pose from the side, frozen mid-stride.",
        "Sprint start": "Sprinter driving forward from a low starting stance, seen from the side with the full body visible.",
        "Jump over obstacle": "Full-body action pose clearing a low obstacle, frozen midway through the jump with a clear silhouette.",
        "Frisbee throw": "Full-body action pose releasing a flying disc with a backhand throw, showing the throwing arm and disc clearly.",
        "Frisbee jump and catch": "Person leaping to catch an airborne flying disc, with the full body and disc in frame.",
        "Climbing a wall": "Athlete climbing an indoor climbing wall, shown in three-quarter view with hands and feet visibly placed on holds.",
        "Searching a trail": "Person moving through a trail scene, scanning the ground for clues, with an attentive posture and full body in frame.",
        "Find and point": "Person crouching and pointing toward a newly found object, with both the gesture and object visible.",
        "Arms crossed": "Standing with arms crossed, shoulders relaxed, facing slightly toward the camera.",
        "Turning to look back": "Three-quarter rear view, turning the head to look back over one shoulder.",
        "Neutral reference pose": "Full-body neutral A-pose, arms slightly out, feet shoulder width apart and a plain backdrop.",
    },
}
POSE_PRESETS.update({
    "Vikings": {
        "Longship at sea": "A Norse longship with a carved prow on rolling waves, full ship in side view.",
        "Viking portrait": "A historically inspired Norse traveler in a cloak and simple helmet, three-quarter portrait.",
        "Knotwork shield": "A centered round Viking shield with a raised boss and interwoven Norse ornament.",
        "Raven and compass": "A raven perched over a decorative compass rose surrounded by Nordic knotwork.",
    },
    "Hearts": {
        "Intertwined hearts": "Two intertwined hearts with clean overlapping outlines, centered on the canvas.",
        "Floral heart": "A heart-shaped wreath of flowers and leaves with an open center.",
        "Winged heart": "A centered heart with symmetrical feathered wings fully in frame.",
        "Anatomical heart": "An anatomical heart as a clean botanical-style ink study, centered and fully in frame.",
    },
    "American patriot": {
        "Eagle and flag": "A bald eagle in front of a waving United States flag, centered with the wings fully in frame.",
        "Stars and stripes shield": "A symmetrical shield with stars and stripes, strong outlines, and space around the edges.",
        "Liberty bell": "A centered Liberty Bell with its recognizable crack, framed by a simple ring of stars.",
        "Liberty torch": "The Statue of Liberty torch as a standalone emblem with a bold silhouette.",
    },
    "Coins & medallions": {
        "Side-profile coin": "A head in profile on the face of a round commemorative coin, viewed straight on.",
        "High-relief medallion": "A centered round medallion with bold raised features and an empty rim.",
        "Double-ring coin": "A round coin design with two concentric rings and a prominent central emblem.",
        "Octagonal token": "An octagonal commemorative token, front view, with a raised edge and centered emblem.",
    },
    "Pirates": {
        "Pirate captain": "A pirate captain in a tricorn and long coat, centered in a three-quarter portrait.",
        "Tall ship": "A pirate tall ship in full sail, photographed from the side with the whole ship visible.",
        "Treasure chest": "An open treasure chest with coins, viewed from a readable three-quarter angle.",
        "Compass and anchor": "A nautical emblem combining a compass rose, anchor, and rope.",
    },
    "Skulls": {
        "Front-view skull": "A centered symmetrical human skull from the front, showing clear bony contours.",
        "Floral skull": "A front-view skull framed by roses and leaves.",
        "Decorated calavera": "A decorative calavera with symmetrical floral motifs and strong outlines.",
        "Animal skull": "A front-view animal skull, with horns or antlers if appropriate to the species, fully in frame.",
    },
    "Greek mythology": {
        "Athena and owl": "Athena beside an owl, composed as a classical profile medallion.",
        "Medusa portrait": "Medusa in front view, with a symmetrical arrangement of snakes framing her face.",
        "Pegasus in flight": "Pegasus in flight, wings extended, with the complete silhouette visible.",
        "Poseidon and waves": "Poseidon above stylized waves, arranged like a classical carved relief.",
    },
    "Faith & traditions": {
        "Cross and olive branches": "A simple cross framed by a balanced wreath of olive branches.",
        "Star of David": "A centered Star of David with a clean geometric layout and a restrained decorative frame.",
        "Crescent and star": "A centered crescent and star emblem with a geometric border.",
        "Lotus and Dharma wheel": "A lotus beneath an eight-spoked Dharma wheel, centered and presented respectfully.",
        "Om and lotus": "The Om symbol centered above a lotus in a balanced ornamental composition.",
        "Tree of life": "A symmetrical tree with interwoven roots and branches, framed by an open circular composition.",
    },
    "Dragons": {
        "Dragon in flight": "A dragon soaring with both wings outstretched, full body and tail visible in three-quarter view.",
        "Dragon eating": "A dragon eating a large piece of fruit, shown in profile with the head and forelimbs clearly visible.",
        "Dragon landing": "A dragon landing on a rock with wings spread and claws touching down.",
        "Dragon climbing": "A dragon climbing a stone wall, side view, with its claws visibly gripping the stone.",
        "Coiled dragon": "A long dragon coiled around a central motif, with the head and tail clearly defined.",
        "Dragon and egg": "A curled dragon sheltering an egg, with an open silhouette and the egg fully visible.",
    },
    "Heraldry & badges": {
        "Crest and laurel": "A symmetrical heraldic crest flanked by laurel branches, with a blank banner underneath.",
        "Botanical emblem": "A centered botanical badge with leaves, flowers, and a clear outer silhouette.",
        "Mountain badge": "A mountain, pine trees, and sun arranged in a compact circular outdoor badge.",
        "Art Deco monogram frame": "A symmetrical Art Deco monogram frame with space in the center for initials.",
    },
})

def compose_frame(image, svg, settings, geometry=None):
    if settings.shape == "None":
        return image, svg
    geometry = geometry or settings.geometry(image.size)
    ix, iy = geometry.image_xy
    fx, fy = geometry.frame_xy
    framed = Image.new("RGBA", geometry.canvas)
    frame = Image.new("RGBA", geometry.frame)
    border = draw_border(frame, settings.shape, settings.width, settings.color, settings.style, vector=svg is not None)
    if settings.placement == "Outside frame":
        framed.alpha_composite(frame, (fx, fy))
        framed.paste(image, (ix, iy))
    else:
        framed.paste(image, (ix, iy))
        framed.alpha_composite(frame, (fx, fy))
    if settings.placement == "Shape cutout":
        outline = perimeter(settings.shape, geometry.frame, 0) + (fx, fy)
        framed = cutout_mask(framed, outline)
    if svg is None:
        return framed, None
    source = f'<g transform="translate({ix} {iy})">{svg}</g>'
    decoration = f'<g transform="translate({fx} {fy})">{border}</g>'
    content = source + decoration
    if settings.placement == "Outside frame":
        outer = f"M0,0H{framed.width}V{framed.height}H0Z"
        inner = f"M{ix},{iy}h{image.width}v{image.height}h-{image.width}Z"
        content = (f'<defs><clipPath id="outside-frame-band"><path clip-rule="evenodd" '
                   f'd="{outer} {inner}"/></clipPath></defs>\n'
                   f'<g clip-path="url(#outside-frame-band)">{decoration}</g>{source}')
    elif settings.placement == "Shape cutout":
        content = (f'<defs><clipPath id="artwork-outline"><path d="{polygon_path(outline)}"/></clipPath></defs>'
                   f'<g clip-path="url(#artwork-outline)">{content}</g>')
    return framed, svg_document(framed.size, content)


def frame_art(image, svg, shape, stroke, color, style="Solid", placement="Outside frame"):
    return compose_frame(image, svg, ArtFrame(shape, stroke, color, style, placement))


SIZES = {
    "Square · 1024 × 1024": (1024, 1024),
    "Portrait · 1024 × 1536": (1024, 1536),
    "Landscape · 1536 × 1024": (1536, 1024),
    "Square HD · 2048 × 2048": (2048, 2048),
    "Portrait HD · 1440 × 1920": (1440, 1920),
    "Landscape HD · 1920 × 1080": (1920, 1080),
    "Landscape 4K · 3840 × 2160": (3840, 2160),
}


def svg_document(size, contents, view=None):
    width, height = size
    vx, vy = view or size
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {vx} {vy}" preserveAspectRatio="none">\n'
        f'{contents}\n</svg>\n'
    )


def local_art(style, size, seed="", black_background=False):
    if not seed:
        seed = token_hex(8)
    random = Random(int.from_bytes(sha256(seed.encode()).digest(), "big"))
    palette = random.choice((
        ("#141c32", "#3a8589", "#ecb46b", "#dc6b59", "#f8e4be"),
        ("#211b34", "#6d568c", "#dc9389", "#b2d0bd", "#f9e7c8"),
        ("#132521", "#4a7658", "#cd6947", "#dfaa5d", "#eee1bc"),
    ))
    if style in ("Engraving pattern", "Engraving mandala"):
        palette = ("#f7f3e9", "#161815", "#161815", "#161815", "#161815")
        if black_background:
            palette = (palette[0], *("#ede7da",) * 4)
    width, height = size
    if style == "Blank canvas":
        color = "#000000" if black_background else "#ffffff"
        return Image.new("RGB", size, color), svg_document(
            size, f'<rect width="{width}" height="{height}" fill="{color}"/>')
    background = "#000000" if black_background else palette[0]
    if style in CURVE_STYLES:
        svg = geometric_art(style, size, palette, background, random)
        return render_art_svg(svg).convert("RGB"), svg
    art = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(art)
    shapes = [f'<rect width="{width}" height="{height}" fill="{background}"/>']

    def polygon(points, color):
        points = [(round(x, 2), round(y, 2)) for x, y in points]
        draw.polygon(points, fill=color)
        coordinates = " ".join(f"{x:g},{y:g}" for x, y in points)
        shapes.append(f'<polygon fill="{color}" points="{coordinates}"/>')

    def ellipse(x, y, rx, ry, color):
        draw.ellipse((x - rx, y - ry, x + rx, y + ry), fill=color)
        shapes.append(f'<ellipse cx="{x:g}" cy="{y:g}" rx="{rx:g}" ry="{ry:g}" fill="{color}"/>')

    if style in MANDALA_STYLES:
        draw_mandala(style, size, palette, background, random, polygon, ellipse)
    elif style in ("Rosette", "Engraving pattern"):
        radius = min(size) * 0.43
        petals = random.choice((9, 12, 15))
        for layer in range(6):
            length = radius * (1 - layer * 0.132)
            for petal in range(petals):
                angle = 2 * math.pi * (petal + layer / 2) / petals
                points = []
                for step in range(40):
                    phase = step * 2 * math.pi / 40
                    x = length * (0.55 + 0.45 * math.cos(phase))
                    y = length * 0.12 * math.sin(phase)
                    points.append((width / 2 + x * math.cos(angle) - y * math.sin(angle),
                                   height / 2 + x * math.sin(angle) + y * math.cos(angle)))
                color = palette[1 + layer % 4] if style == "Rosette" else (
                    background if layer % 2 else palette[1]
                )
                polygon(points, color)
        ellipse(width / 2, height / 2, radius * 0.095, radius * 0.095, palette[-1])
    elif style in ("Sunburst", "Art Deco fan"):
        rays = random.choice((16, 24, 32))
        radius = math.hypot(width, height)
        origin = (width / 2, height / 2 if style == "Sunburst" else height * 0.85)
        for ray in range(rays):
            angle = math.tau * ray / rays
            outer = [(origin[0] + radius * math.cos(a), origin[1] + radius * math.sin(a))
                     for a in (angle, angle + math.tau / rays * 0.6)]
            polygon([origin, *outer], palette[1 + ray % 4])
        for ring in range(3, 0, -1):
            r = min(size) * (0.08 + ring * 0.035)
            ellipse(*origin, r, r, palette[ring])
    elif style == "Geometric mosaic":
        step = max(1, round(min(size) / random.choice((9, 12, 15))))
        for y in range(0, height, step):
            for x in range(0, width, step):
                end_x, end_y = min(x + step, width), min(y + step, height)
                a, b, c, d = (x, y), (end_x, y), (end_x, end_y), (x, end_y)
                halves = ((a, b, c), (a, c, d)) if random.randrange(2) else ((a, b, d), (b, c, d))
                for half in halves:
                    polygon(half, random.choice((background, *palette[1:])))
    else:
        sun = min(size) * 0.105
        ellipse(width * 0.7, height * 0.28, sun, sun, palette[-1])
        for layer in range(5):
            phase = random.random() * math.tau
            points = []
            for step in range(101):
                position = step / 100
                wave = 0.075 * math.sin(position * 9 + phase) + 0.045 * math.sin(position * 18 + phase)
                points.append((width * position, height * (0.38 + layer * 0.12 + wave)))
            polygon(points + [(width, height), (0, height)], palette[1 + layer % 3])
    return art, svg_document(size, "\n".join(shapes))


def geometric_art(style, size, palette, background, random):
    width, height = size
    cx, cy = width / 2, height / 2
    scale = min(size) / 2
    phase = random.uniform(0, math.tau)
    if style == "Guilloché rosette":
        cycles = random.choice((12, 16, 20))
        rings = [(0.66 + layer * 0.008, 0.16, phase + layer * 0.29, 0.003)
                 for layer in range(10)]
    elif style == "Harmonic rings":
        cycles = random.choice((5, 6, 8))
        rings = [(0.17 + layer * 0.105, 0.036 + layer * 0.004, phase + layer * 0.41, 0.012)
                 for layer in range(7)]
    else:
        cycles = random.choice((7, 9, 11))
        rings = [(0.30, 0.12, phase, 0.025), (0.52, 0.17, phase + math.pi, 0.019),
                 (0.74, 0.04, phase, 0.028), (0.86, 0.025, phase, 0.009)]

    def curve(base, amplitude, offset):
        steps = cycles * 4
        step = math.tau / steps

        def sample(theta):
            c, s = math.cos(theta), math.sin(theta)
            angle = cycles * theta + offset
            radius = scale * (base + amplitude * math.cos(angle))
            slope = -scale * amplitude * cycles * math.sin(angle)
            return cx + radius * c, cy + radius * s, slope * c - radius * s, slope * s + radius * c

        first = previous = sample(0)
        commands = [f"M{first[0]:.3f},{first[1]:.3f}"]

        def append_segment(start, end, left, right):
            x0, y0, dx0, dy0 = left
            x1, y1, dx1, dy1 = right
            tangent = (end - start) / 3
            c1x, c1y = x0 + dx0 * tangent, y0 + dy0 * tangent
            c2x, c2y = x1 - dx1 * tangent, y1 - dy1 * tangent
            middle = (start + end) / 2
            exact = sample(middle)
            fitted_x = (x0 + x1 + 3 * (c1x + c2x)) / 8
            fitted_y = (y0 + y1 + 3 * (c1y + c2y)) / 8
            # Subdivide where the cubic drifts from the analytic curve.
            if math.hypot(exact[0] - fitted_x, exact[1] - fitted_y) > 0.12:
                append_segment(start, middle, left, exact)
                append_segment(middle, end, exact, right)
                return
            commands.append(f"C{c1x:.3f},{c1y:.3f} {c2x:.3f},{c2y:.3f} {x1:.3f},{y1:.3f}")

        for index in range(1, steps + 1):
            end = index * step
            current = first if index == steps else sample(end)
            append_segment((index - 1) * step, end, previous, current)
            previous = current
        commands.append("Z")
        return " ".join(commands)

    shapes = [f'<rect width="{width}" height="{height}" fill="{background}"/>']
    for index, (base, amplitude, offset, half_width) in enumerate(rings):
        outer = curve(base + half_width, amplitude, offset)
        inner = curve(base - half_width, amplitude, offset)
        # A filled compound path keeps the open center and can be recolored as a shape.
        shapes.append(f'<path fill="{palette[1 + index % 4]}" fill-rule="evenodd" d="{outer} {inner}"/>')
    return svg_document(size, "\n".join(shapes))


def draw_mandala(style, size, palette, background, random, polygon, ellipse):
    cx, cy = (edge / 2 for edge in size)
    radius = min(size) * 0.44
    sectors = random.choice((8, 10, 12, 16))
    turn = math.tau / sectors
    phase = random.choice((0, turn / 4))
    geometric = style == "Geometric mandala"

    def polar(distance, angle):
        return cx + radius * distance * math.cos(angle), cy + radius * distance * math.sin(angle)

    for band, outer in enumerate((1.0, 0.79, 0.58, 0.36)):
        color = palette[1 + band % 4]
        ring = radius * outer
        ellipse(cx, cy, ring, ring, color)
        ellipse(cx, cy, ring * 0.975, ring * 0.975, background)
        for sector in range(sectors):
            angle = phase + (sector + 0.5 * (band % 2)) * turn
            if geometric:
                points = [polar(outer * distance, angle + offset * turn)
                          for distance, offset in ((0.94, 0), (0.81, 0.35), (0.68, 0), (0.81, -0.35))]
            else:
                points = [polar(outer * (0.81 + 0.13 * math.cos(s)), angle + turn * 0.35 * math.sin(s))
                          for s in (index * math.tau / 32 for index in range(32))]
            polygon(points, color)
            x, y = polar(outer * 0.81, angle)
            dot = radius * outer * 0.024
            ellipse(x, y, dot, dot, background)
            x, y = polar(outer * 0.91, angle + turn * 0.5)
            ellipse(x, y, dot * 0.70, dot * 0.70, color)
    ellipse(cx, cy, radius * 0.14, radius * 0.14, palette[-1])
    ellipse(cx, cy, radius * 0.10, radius * 0.10, background)
    ellipse(cx, cy, radius * 0.053, radius * 0.053, palette[1])


TRACE_DETAIL = {"Clean": (1200, 6, 5, 20), "High": (2200, 1, 7, 12), "Fine": (3000, 0, 8, 7)}


def mask_path(mask):
    # Pixel-edge paths retain thin lines and isolated pixels that contour
    # approximation would collapse. Merge vertically adjacent equal runs.
    active = {}
    paths = []
    for y, row in enumerate(np.pad(mask != 0, ((0, 1), (1, 1)))):
        spans = set(zip(*np.flatnonzero(row[1:] != row[:-1]).reshape(-1, 2).T))
        for span in active.keys() - spans:
            left, right = span
            top = active.pop(span)
            paths.append(f"M{left},{top}H{right}V{y}H{left}Z")
        for span in spans - active.keys():
            active[span] = y
    return "".join(paths)


def render_art_svg(svg, size=None):
    import resvg_py

    with Image.open(BytesIO(resvg_py.svg_to_bytes(svg_string=svg))) as rendered:
        preview = rendered.convert("RGBA")
    if size is not None and preview.size != size:
        return preview.resize(size, Image.Resampling.LANCZOS)
    return preview


def trace_art(image, style, size, foreground=None, detail="High", *, transparent=False):
    import vtracer
    from xml.etree import ElementTree as ET

    fitted = ImageOps.fit(image.convert("RGB"), size, Image.Resampling.LANCZOS)
    max_edge, speckle, precision, layers = TRACE_DETAIL[detail]
    fitted.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    if style == "Black & white":
        _, pixels = cv2.threshold(np.asarray(fitted.convert("L")), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        indexed = Image.fromarray(pixels // 255, mode="P")
        indexed.putpalette([0, 0, 0, 255, 255, 255])
    elif style == "Three-tone poster":
        pixels = np.asarray(fitted.convert("L"))
        indexed = Image.fromarray((pixels.astype(np.uint16) * 3 // 256).astype(np.uint8), mode="P")
        indexed.putpalette([15, 17, 20, 108, 114, 122, 247, 242, 229])
    elif style == "Limited palette":
        indexed = fitted.quantize(colors=TRACE_STYLES[style], dither=Image.Dither.NONE)
    else:
        indexed = fitted
    trace_image = indexed.convert("RGB")
    if foreground is not None:
        mask = cv2.resize(foreground, fitted.size, interpolation=cv2.INTER_NEAREST)
        trace_image = black_background(trace_image, mask)
    png = BytesIO()
    trace_image.save(png, format="PNG")
    result = vtracer.convert_raw_image_to_svg(
        png.getvalue(), img_format="png", colormode="color", hierarchical="stacked", mode="spline",
        filter_speckle=speckle, color_precision=precision, layer_difference=layers,
        corner_threshold=60, length_threshold=3, path_precision=4,
    )
    paths = []
    for path in ET.fromstring(result):
        # VTracer outputs local path data and transforms. Drop inherited namespaces.
        path.tag = path.tag.rsplit("}", 1)[-1]
        paths.append(ET.tostring(path, encoding="unicode"))
    # A vector underpaint closes rendered gaps without embedding a raster.
    # For a transparent source this stays inside the original alpha outline.
    pixels = np.asarray(trace_image)
    backing = tuple(np.median(np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1])), axis=0).astype(int))
    base = f'<rect id="trace-underpaint" width="{fitted.width}" height="{fitted.height}" fill="#%02x%02x%02x"/>' % backing
    if foreground is not None:
        subject = mask_path(mask)
        background = [] if transparent else [f'<rect width="{fitted.width}" height="{fitted.height}" fill="#000000"/>']
        clip = f'<defs><clipPath id="subject"><path clip-rule="evenodd" d="{subject}"/></clipPath></defs>'
        paths = [*background, clip, '<g clip-path="url(#subject)">', base, *paths, '</g>']
    else:
        paths.insert(0, base)
    svg = svg_document(size, "\n".join(paths), fitted.size)
    preview_svg = svg_document(fitted.size, "\n".join(paths), fitted.size)
    return render_art_svg(preview_svg, size), svg


def black_background(image, foreground):
    return Image.composite(image, Image.new("RGB", image.size), Image.fromarray(foreground))


def styled_prompt(prompt, style):
    return f"{prompt}\nVisual style: {AI_STYLES[style]}."


def variation_prompt(prompt, variation):
    return f"{prompt}\nPose or variation: {variation}" if variation else prompt


def cloud_art(provider, key, prompt, style, size, *, model=None, quality=None, save_original=None, on_usage=None,
              preserve_aspect=False):
    width, height = size
    prompt = styled_prompt(prompt, style)
    if provider == "OpenAI":
        native = "%dx%d" % native_openai_size(size)
        response = image_request(provider, "https://api.openai.com/v1/images/generations",
                                 {"Authorization": f"Bearer {key}"}, json={
                                     "model": model or OPENAI_MODELS[0], "prompt": prompt, "size": native,
                                     "quality": quality or "high", "output_format": "png",
                                 })
    elif provider == "Google Gemini":
        divisor = math.gcd(width, height)
        aspect = f"{width // divisor}:{height // divisor}"
        model = model or next(iter(GEMINI_MODELS))
        resolution = (quality or "1K").upper()
        if model not in GEMINI_MODELS or resolution not in GEMINI_MODELS[model][1]:
            raise ValueError("Choose a supported Gemini image model and resolution.")
        endpoint = "https://generativelanguage.googleapis.com/v1beta"
        if model == "gemini-2.5-flash-image":
            response = image_request(provider, f"{endpoint}/models/{model}:generateContent",
                                     {"x-goog-api-key": key}, json={
                                         "contents": [{"parts": [{"text": prompt}]}],
                                         "generationConfig": {"responseModalities": ["IMAGE"],
                                                              "imageConfig": {"aspectRatio": aspect}},
                                     })
        else:
            response = image_request(provider, f"{endpoint}/interactions",
                                     {"x-goog-api-key": key, "Api-Revision": "2026-05-20"}, json={
                                         "model": model, "input": prompt, "store": False,
                                         "response_format": {"type": "image", "delivery": "inline", "mime_type": "image/png",
                                                             "aspect_ratio": aspect, "image_size": resolution},
                                     })
    else:
        raise ValueError("Unsupported image provider.")
    payload = {}
    encoded = None
    try:
        payload = response.json()
        if provider == "Google Gemini" and model != "gemini-2.5-flash-image":
            parts = (block for step in payload.get("steps", []) if step.get("type") == "model_output"
                     for block in step.get("content", []))
            encoded = next(block["data"] for block in parts if block.get("type") == "image" and block.get("data"))
        elif provider == "Google Gemini":
            parts = (part for candidate in payload.get("candidates", [])
                     for part in candidate.get("content", {}).get("parts", []))
            encoded = next(part["inlineData"]["data"] for part in parts
                           if part.get("inlineData", {}).get("mimeType", "").startswith("image/"))
        else:
            encoded = payload["data"][0]["b64_json"]
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, StopIteration):
        raise RuntimeError(f"{provider} did not return a usable image. Check the prompt and try again.") from None
    finally:
        if on_usage is not None and isinstance(payload, dict):
            on_usage(payload, bool(encoded))
    try:
        image_bytes = base64.b64decode(encoded, validate=True)
        with Image.open(BytesIO(image_bytes), formats=["PNG", "JPEG", "WEBP"]) as image:
            image_format = image.format
            original = image.convert("RGB")
    except (ValueError, TypeError, KeyError, IndexError, OSError, StopIteration):
        raise RuntimeError(f"{provider} did not return a usable image. Check the prompt and try again.") from None
    if save_original is not None:
        save_original(image_bytes, image_format)
    if preserve_aspect:
        return ImageOps.contain(original, size, Image.Resampling.LANCZOS)
    return ImageOps.fit(original, size, Image.Resampling.LANCZOS)


def image_request(provider, url, headers, **payload):
    try:
        response = requests.post(url, headers=headers, timeout=(15, 300), allow_redirects=False, **payload)
    except requests.RequestException:
        raise RuntimeError(f"Could not reach {provider} or the request timed out. Check your connection.") from None
    if response.status_code != 200:
        detail = {
            400: "Check the prompt and your project's access to the image model.",
            401: "Check your API key.",
            402: "Check your account credits.",
            403: "The provider blocked the request. Check your permissions or prompt.",
            404: "The image model may not be available to your account.",
            429: "Check your API quota, billing, and rate limits.",
        }.get(response.status_code, "Try again later.")
        raise RuntimeError(f"{provider} returned HTTP {response.status_code}. {detail}")
    return response


def save_art(path, image, svg):
    with atomic_output(path) as temp:
        if path.suffix.lower() == ".svg":
            temp.write_text(svg, encoding="utf-8")
        else:
            image.save(temp, format="PNG")
