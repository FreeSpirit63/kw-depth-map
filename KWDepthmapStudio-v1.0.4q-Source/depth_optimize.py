# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
"""Local corrections in the original depth-map coordinate system."""
import cv2
import numpy as np


def apply_correction(base, correction, inverted):
    if correction is None:
        return base
    adjusted = base - correction if inverted else base + correction
    return np.clip(adjusted, 0, 65535).astype(np.uint16)


def selection_region(selection, foreground, margin):
    mask = selection if foreground is None else cv2.bitwise_and(selection, foreground)
    x, y, w, h = cv2.boundingRect(mask)
    if not w or not h:
        raise ValueError("Paint a selection inside the subject first.")
    top, left = max(0, y-margin), max(0, x-margin)
    bottom, right = min(mask.shape[0], y+h+margin), min(mask.shape[1], x+w+margin)
    return (left, top, right, bottom), mask[top:bottom, left:right]


def feather(mask, radius):
    distance = cv2.distanceTransform(np.pad(mask, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    weight = np.clip(distance / max(1, radius), 0, 1)
    return weight * weight * (3 - 2 * weight)


def blend_region(depth, box, target, weight):
    result = depth.copy()
    left, top, right, bottom = box
    region = result[top:bottom, left:right]
    values = region + (target - region.astype(np.float32)) * weight
    region[:] = np.clip(np.rint(values), 0, 65535).astype(np.uint16)
    return result


def refine_selection(photo, depth, foreground, selection, radius, inverted, predict):
    box, mask = selection_region(selection, foreground, max(24, radius * 2))
    left, top, right, bottom = box
    baseline = depth[top:bottom, left:right].astype(np.float32)
    local = predict(photo.crop(box))
    local = cv2.resize(local.astype(np.float32), (right-left, bottom-top), interpolation=cv2.INTER_CUBIC)
    if inverted:
        local = -local
    # Match the local prediction to the surrounding subject; never normalize
    # an isolated crop to the full black-to-white range.
    valid = np.ones(mask.shape, bool) if foreground is None else foreground[top:bottom, left:right] != 0
    context = valid & (mask == 0)
    if np.count_nonzero(context) < max(32, .05 * np.count_nonzero(valid)):
        context = valid
    low, high = np.percentile(local[context], (5, 95))
    base_low, base_high = np.percentile(baseline[context], (5, 95))
    if high - low < 1e-7 or base_high - base_low < 16:
        raise ValueError("Too little surrounding depth variation to align this crop. Select a wider area.")
    gain = (base_high-base_low) / (high-low)
    offset = np.median(baseline[context] - local[context] * gain)
    aligned = local * gain + offset
    # Transfer local shape and detail without allowing a crop to shift the entire subject.
    difference = np.clip(aligned-baseline, -16384, 16384)
    result = blend_region(depth, box, baseline+difference, feather(mask, radius*.6))
    disagreement = np.zeros(depth.shape, np.uint8)
    disagreement[top:bottom, left:right] = np.where((mask != 0) & (np.abs(difference) > 3277), 255, 0)
    return result, disagreement


def order_pins(depth, foreground, near, far, radius, gap, inverted):
    if near == far:
        raise ValueError("Place the two pins at different points.")
    for x, y in (near, far):
        if foreground is not None and not foreground[y, x]:
            raise ValueError("Place both pins inside the foreground.")
    a, b = (float(depth[y, x]) for x, y in (near, far))
    sign = -1 if inverted else 1
    if (a-b)*sign >= gap:
        return depth.copy()
    middle = np.clip((a+b)/2, gap/2, 65535-gap/2)
    changes = middle+sign*gap/2-a, middle-sign*gap/2-b
    result = depth.astype(np.float32)
    for point, other, change in ((near, far, changes[0]), (far, near, changes[1])):
        x, y = point
        left, top = max(0, x-radius), max(0, y-radius)
        right, bottom = min(depth.shape[1], x+radius+1), min(depth.shape[0], y+radius+1)
        yy, xx = np.ogrid[top:bottom, left:right]
        d = np.hypot(xx-x, yy-y)
        other_d = np.hypot(xx-other[0], yy-other[1])
        weight = np.maximum(0, 1 - (d/radius)**2)**2 * other_d**2 / (other_d**2 + d**2)
        if foreground is not None:
            valid = ((foreground[top:bottom, left:right] != 0) & (d < radius)).astype(np.uint8)
            _, labels = cv2.connectedComponents(valid)
            weight *= labels == labels[y-top, x-left]
        result[top:bottom, left:right] += change * weight
    return np.clip(np.rint(result), 0, 65535).astype(np.uint16)


def adjust_surface(depth, foreground, selection, radius, shape, detail):
    box, mask = selection_region(selection, foreground, radius)
    left, top, right, bottom = box
    values = depth[top:bottom, left:right].astype(np.float32)
    valid = np.ones_like(values) if foreground is None else (foreground[top:bottom, left:right] != 0).astype(np.float32)
    sigma = max(1, min(radius / 5, 20))
    smooth = cv2.GaussianBlur(values * valid, (0, 0), sigma)
    smooth /= np.maximum(.0001, cv2.GaussianBlur(valid, (0, 0), sigma))
    center = np.median(values[mask != 0])
    target = center + (smooth-center) * shape + (values-smooth) * detail
    return blend_region(depth, box, target, feather(mask, radius*.6))
