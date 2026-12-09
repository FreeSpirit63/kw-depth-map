# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from PIL import Image, ImageDraw


def illustrations():
    return (
        landscape(), artwork(), relief(), mask_edit(), comparison(), project(), border(),
    )


def panel(color):
    image = Image.new("RGB", (440, 144), color)
    draw = ImageDraw.Draw(image)
    for y in range(14, image.height, 14):
        for x in range(14, image.width, 14):
            draw.point((x, y), fill="#65788d")
    return image, draw


def landscape():
    image, draw = panel("#23364b")
    draw.ellipse((255, 17, 300, 62), fill="#fae0a5")
    draw.polygon(((10, 128), (122, 36), (178, 91), (227, 56), (333, 128)), fill="#60788e")
    draw.polygon(((52, 137), (173, 60), (226, 112), (282, 82), (420, 137)), fill="#91a9b7")
    draw.polygon(((122, 144), (227, 103), (268, 124), (345, 99), (440, 139), (440, 144)), fill="#d6e5e7")
    return image


def artwork():
    image, draw = panel("#352949")
    cx, cy = 220, 72
    for radius, color in ((57, "#8d6caf"), (48, "#d49ccb"), (39, "#eead90"), (27, "#6f568d")):
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=color, width=3)
    for dx, dy in ((0, -29), (29, 0), (0, 29), (-29, 0)):
        x, y = cx + dx, cy + dy
        draw.polygon(((x, y - 12), (x + 11, y), (x, y + 12), (x - 11, y)), fill="#f5c39d")
    draw.ellipse((208, 60, 232, 84), fill="#e68ca5")
    for x in (144, 296):
        draw.ellipse((x - 4, 68, x + 4, 76), fill="#d49ccb")
    return image


def relief():
    image, draw = panel("#3c3028")
    for lift, color in ((24, "#755131"), (15, "#a16d3c"), (7, "#ca9357"), (0, "#edbe7a")):
        points = ((104, 69 + lift), (222, 20 + lift), (334, 69 + lift), (220, 116 + lift))
        draw.polygon(points, fill=color)
        draw.line((*points, points[0]), fill="#fad09c", width=2)
    draw.ellipse((167, 46, 272, 79), fill="#b57a45")
    draw.ellipse((179, 44, 260, 70), fill="#f6d8a7")
    draw.ellipse((197, 44, 242, 63), fill="#ffe6ba")
    return image


def mask_edit():
    image, draw = panel("#253f3d")
    outline = ((122, 100), (173, 39), (218, 27), (264, 48), (310, 94), (262, 112), (164, 119))
    draw.polygon(outline, fill="#49877e")
    draw.line((*outline, outline[0]), fill="#92d8bd", width=3)
    for x, y in outline:
        draw.rectangle((x - 4, y - 4, x + 4, y + 4), fill="#d9f7e7")
    draw.line(((230, 83), (301, 36)), fill="#ecc992", width=12)
    draw.polygon(((223, 87), (231, 72), (241, 87)), fill="#fff0cf")
    draw.ellipse((207, 83, 224, 100), outline="#f4daab", width=2)
    return image


def comparison():
    image, draw = panel("#302f48")
    for x, frame, contour in ((79, "#4d697d", "#a4ccda"), (234, "#765786", "#e0adce")):
        draw.rounded_rectangle((x, 27, x + 125, 117), radius=7, fill=frame, outline=contour, width=2)
        for inset in (0, 9, 18):
            draw.ellipse((x + 26 + inset, 46 + inset // 2, x + 99 - inset, 96 - inset // 2),
                         outline=contour, width=2)
    draw.line((220, 29, 220, 115), fill="#fae4dc", width=2)
    return image


def project():
    image, draw = panel("#233d38")
    draw.polygon(((114, 42), (182, 42), (200, 53), (326, 53), (326, 112), (114, 112)), fill="#518b70")
    draw.rounded_rectangle((179, 20, 268, 100), radius=6, fill="#c3e6ce")
    for y, width in ((37, 49), (48, 56), (59, 37)):
        draw.line((194, y, 194 + width, y), fill="#4a7667", width=3)
    draw.polygon(((108, 74), (326, 74), (307, 121), (123, 121)), fill="#80baa0")
    draw.line((123, 121, 307, 121), fill="#b6dcca", width=3)
    return image


def border():
    image, draw = panel("#3c3028")
    draw.rounded_rectangle((117, 16, 323, 128), radius=18, outline="#dda76b", width=6)
    draw.rounded_rectangle((132, 30, 308, 114), radius=10, outline="#f5d396", width=2)
    for x in range(153, 298, 24):
        for y in (16, 128):
            draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill="#ffe1ad")
    draw.ellipse((208, 61, 232, 83), outline="#aa815d", width=2)
    return image
