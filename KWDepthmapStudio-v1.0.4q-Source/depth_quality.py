# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import cv2
import numpy as np
from PIL import Image


AUTO_QUALITY = "Auto quality check"


def correct_photo(image):
    """Make a mild exposure/contrast variant without changing the source photo."""
    gray = np.asarray(image.convert("L"))[::4, ::4]
    low, high = np.percentile(gray, (1, 99))
    median = float(np.median(gray))
    if high - low < 7 or (35 <= median <= 215 and high - low >= 140):
        return image
    levels = np.arange(256, dtype=np.float32)
    adjusted = (levels - low) * (215 / max(75, high - low)) + 20
    lut = np.clip(levels * 0.58 + adjusted * 0.42, 0, 255).astype(np.uint8)
    return image.point(lut.tolist() * 3)


def evaluate_depth(image, reference, flipped, alternate, tiled=None):
    # Check a common pixel grid so upsampling alone cannot win the comparison.
    scale = min(1, 640 / max(reference.shape))
    size = tuple(max(1, round(edge * scale)) for edge in reference.shape[::-1])
    views = (reference, flipped, alternate)
    samples = [cv2.resize(view, size, interpolation=cv2.INTER_AREA) for view in views]
    consensus = np.median(samples, axis=0).astype(np.float32)
    span = float(np.ptp(np.percentile(consensus, (5, 95))))
    if span < 1e-8:
        return reference, "Insufficient depth variation to score this image."
    median_error, high_error = np.percentile(np.abs(samples[0] - samples[1]), (50, 95)) / span
    gray = cv2.resize(np.asarray(image.convert("L")), size, interpolation=cv2.INTER_AREA)
    photo_edge = gradient(gray.astype(np.float32))
    # Broad image boundaries can support a depth edge but high texture alone
    # should not manufacture one. Unverified edges receive only a small reward.
    strong_edge = (photo_edge > max(12, np.percentile(photo_edge, 80))).astype(np.float32)
    support = cv2.dilate(strong_edge, np.ones((5, 5), dtype=np.uint8))
    consensus_low = cv2.GaussianBlur(consensus, (0, 0), 3)
    ensemble = (reference * 0.46 + flipped * 0.38 + alternate * 0.16).astype(np.float32)
    candidates = [("global ensemble", ensemble), ("global detail", reference)]
    if tiled is not None:
        candidates.append(("tiled detail", tiled))
    best_name, best_depth, best_score = "", ensemble, float("-inf")
    for name, depth in candidates:
        sample = cv2.resize(depth, size, interpolation=cv2.INTER_AREA)
        broad = cv2.GaussianBlur(sample, (0, 0), 3)
        drift = float(np.mean(np.abs(broad - consensus_low)) / span)
        derivative = np.minimum(gradient(sample) / span, 0.18)
        local = np.minimum(np.abs(sample - cv2.GaussianBlur(sample, (0, 0), 0.85)) / span, 0.12)
        reward = float((derivative * support).mean())
        roughness = float((local * (1 - support)).mean())
        score = 1.8 * reward - 2.4 * drift - 3.0 * roughness
        if score > best_score:
            best_name, best_depth, best_score = name, depth, score
    note = (f"Selected {best_name} from {len(candidates)} candidates · "
            f"Flip disagreement: {median_error:.1%} median, {high_error:.1%} at the 95th percentile")
    return best_depth, note


def gradient(image):
    dx = cv2.Sobel(image, cv2.CV_32F, 1, 0, ksize=3, scale=0.125)
    dy = cv2.Sobel(image, cv2.CV_32F, 0, 1, ksize=3, scale=0.125)
    return cv2.magnitude(dx, dy)


def correct_depth(depth, image, foreground):
    # Operate on a bounded grid, then transfer only the small correction.
    # Large silhouettes and depth steps are left intact.
    scale = min(1, 1600 / max(image.size))
    size = tuple(max(1, round(edge * scale)) for edge in image.size)
    sample = cv2.resize(depth, size, interpolation=cv2.INTER_AREA)
    if min(sample.shape) < 3:
        return depth
    gray = cv2.resize(np.asarray(image.convert("L")), size, interpolation=cv2.INTER_AREA)
    image_edges = gradient(gray.astype(np.float32))
    depth_edges = gradient(sample)
    median = cv2.medianBlur(sample, 3)
    delta = median - sample
    # A jump with neighbors on only one side is a boundary; an isolated spike
    # returns to the neighborhood median along both image axes.
    broad = cv2.GaussianBlur(median, (0, 0), 0.9)
    isolated = (np.abs(delta) > 0.012) & (np.abs(broad - median) < 0.007)
    flat = (image_edges < 7) & (depth_edges < 0.014)
    correction = np.where(isolated & (image_edges < 12), delta * 0.80,
                          np.where(flat, (broad - sample) * 0.42, 0)).astype(np.float32)
    if foreground is not None:
        mask = cv2.resize(foreground, size, interpolation=cv2.INTER_NEAREST)
        boundary = cv2.morphologyEx(mask, cv2.MORPH_GRADIENT, np.ones((5, 5), dtype=np.uint8))
        correction[boundary != 0] = 0
    depth += cv2.resize(correction, image.size, interpolation=cv2.INTER_LINEAR)
    return depth
