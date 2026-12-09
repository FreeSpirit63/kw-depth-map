# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from dataclasses import dataclass

import cv2
import numpy as np


MASK_BRUSHES = ("Keep foreground", "Remove foreground")
BRUSHES = ("Raise depth", "Lower depth", "Smooth depth", "Flatten depth", "Blend across seam",
           "Restore original depth", *MASK_BRUSHES)


@dataclass(frozen=True)
class Stroke:
    brush: str
    radius: int
    amount: int
    points: tuple
    feather: int | None = None


def apply_stroke(depth, foreground, stroke, original=None):
    points = np.asarray(stroke.points, dtype=np.int32)
    radius = stroke.radius
    x, y = np.maximum(0, points.min(axis=0) - radius)
    stop_x, stop_y = np.minimum(depth.shape[::-1], points.max(axis=0) + radius + 1)
    region = np.s_[y:stop_y, x:stop_x]
    brush = np.zeros((stop_y - y, stop_x - x), dtype=np.uint8)
    points -= (x, y)
    if len(points) == 1:
        cv2.circle(brush, tuple(points[0]), radius, 255, -1)
    else:
        cv2.polylines(brush, [points], False, 255, 2 * radius)
        for point in (points[0], points[-1]):
            cv2.circle(brush, tuple(point), radius, 255, -1)
    selected = brush != 0
    if stroke.brush in MASK_BRUSHES:
        if foreground is None:
            foreground = np.full(depth.shape, 255, dtype=np.uint8)
        foreground[region][selected] = 255 if stroke.brush == "Keep foreground" else 0
        return foreground

    values = depth[region]
    strength = stroke.amount / 100
    floor = 0.35 if stroke.feather is None else stroke.feather / 100
    if floor:
        distance = cv2.distanceTransform(np.pad(brush, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        if stroke.feather is None:
            alpha = np.minimum(distance / max(1, radius * floor), 1)
        else:
            fade = np.clip((distance - .955) / max(.4, (radius - 1) * floor), 0, 1)
            alpha = fade * fade * (3 - 2 * fade)
    else:
        alpha = selected
    alpha = alpha * strength
    if stroke.brush == "Smooth depth" and stroke.feather is None:
        target = cv2.GaussianBlur(values, (0, 0), max(1, radius / 5))
    elif stroke.brush in ("Smooth depth", "Blend across seam"):
        sigma = max(1, radius / (2.6 if stroke.brush == "Blend across seam" else 5))
        padding = round(3 * sigma)
        top, left = max(0, y - padding), max(0, x - padding)
        sample = depth[top:stop_y + padding, left:stop_x + padding]
        blurred = cv2.GaussianBlur(sample, (0, 0), sigma)
        target = blurred[y - top:stop_y - top, x - left:stop_x - left]
    elif stroke.brush == "Restore original depth":
        if original is None:
            return foreground
        target = original[region]
    elif stroke.brush == "Flatten depth":
        px, py = points[0]
        target = float(values[py, px])
    else:
        direction = 1 if stroke.brush == "Raise depth" else -1
        target = values.astype(np.float32) + direction * 32768
    changed = values * (1 - alpha) + target * alpha
    values[:] = np.clip(np.rint(changed), 0, 65535).astype(np.uint16)
    return foreground


def apply_edits(depth, foreground, strokes):
    if not strokes:
        return depth, foreground
    original, depth = depth, depth.copy()
    foreground = foreground.copy() if foreground is not None else None
    for stroke in strokes:
        foreground = apply_stroke(depth, foreground, stroke, original)
    return depth, foreground


def masked_depth(depth, foreground):
    return cv2.copyTo(depth, foreground) if foreground is not None else depth
