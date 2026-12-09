# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import cv2
import numpy as np
from PIL import Image


def tiled_depth(image, size, reference, predict):
    # Keep the global prediction as the low-frequency shape. Tiles supply
    # local detail only, which avoids seams from incompatible relative scales.
    scale = min(1, 3072 / max(image.size))
    width, height = (max(1, round(edge * scale)) for edge in image.size)
    tile_size = min(896, max(448, round(size * 0.65)))
    if max(width, height) <= tile_size:
        return reference
    image = image.resize((width, height), Image.Resampling.LANCZOS)
    global_depth = cv2.resize(reference, image.size, interpolation=cv2.INTER_CUBIC)
    total = np.zeros_like(global_depth)
    weights = np.zeros_like(global_depth)
    depth_range = max(1e-6, float(np.ptp(reference)))

    for y in tile_starts(height, tile_size):
        for x in tile_starts(width, tile_size):
            right, bottom = min(x + tile_size, width), min(y + tile_size, height)
            patch = image.crop((x, y, right, bottom))
            local = predict(patch, min(size, 1036))
            local = cv2.resize(local, patch.size, interpolation=cv2.INTER_CUBIC)
            region = np.s_[y:bottom, x:right]
            baseline = global_depth[region]
            residual = local_detail(local, baseline)
            np.clip(residual, -depth_range * 0.14, depth_range * 0.14, out=residual)
            blend = np.outer(edge_window(patch.height), edge_window(patch.width))
            total[region] += residual * blend
            weights[region] += blend
    # Fading to the reference at low total weights suppresses boundary artifacts.
    return global_depth + total / np.maximum(weights, 0.2)


def tile_starts(length, tile):
    remaining = max(0, length - tile)
    count = int(np.ceil(remaining / (tile * 0.72)))
    return [round(value) for value in np.linspace(0, remaining, count + 1)]


def edge_window(length):
    return np.maximum(0.03, np.hanning(length + 2)[1:-1]).astype(np.float32)


def local_detail(local, baseline):
    smooth = cv2.GaussianBlur(local, (0, 0), 9)
    global_smooth = cv2.GaussianBlur(baseline, (0, 0), 9)
    low, high = np.percentile(smooth[::5, ::5], (10, 90))
    ref_low, ref_high = np.percentile(global_smooth[::5, ::5], (10, 90))
    if high - low <= 1e-6 or ref_high - ref_low <= 1e-6:
        return np.zeros_like(local)
    gain = float(np.clip((ref_high - ref_low) / (high - low), 0.1, 8))
    return (local - smooth) * gain - (baseline - global_smooth)
