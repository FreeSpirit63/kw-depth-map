# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
"""Height fields for shallow reliefs made from photos and graphics."""

from dataclasses import dataclass

import cv2
import numpy as np


STANDARD = "Depth map"
PORTRAIT = "Portrait"
COIN = "Coin / Logo"
ILLUSTRATION = "Illustration"
MODES = (STANDARD, PORTRAIT, COIN, ILLUSTRATION)
PROFILES = ("Flat", "Beveled", "Rounded")
POLARITIES = ("Auto", "Dark marks", "Light marks")

# Surface smoothing and photo texture are independent. A portrait starts
# without any brightness-derived texture.
PRESETS = {PORTRAIT: (65, 0), ILLUSTRATION: (30, 12)}


@dataclass(frozen=True)
class ReliefSurface:
    mode: str = STANDARD
    smoothing: int = 65
    texture: int = 0
    flat_background: bool = True
    polarity: str = "Auto"
    contrast: int = 22
    profile: str = "Beveled"
    edge_mm: float = .18


def profile_weight(coverage, profile, edge_px):
    weight = coverage.astype(np.float32) / 255
    if profile != "Flat":
        inside = (coverage >= 128).astype(np.uint8)
        distance = cv2.distanceTransform(np.pad(inside, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        ramp = np.clip((distance-.5)/edge_px, 0, 1)
        if profile == "Rounded":
            ramp = np.sqrt(ramp * (2-ramp))
        weight *= ramp
    return weight


def graphic_mask(image, alpha, polarity, contrast):
    """A graphic is raised by coverage, not by the brightness inside a mark."""
    luma = np.asarray(image.convert("L"))
    opacity = None if alpha is None else np.asarray(alpha, np.uint8)
    if opacity is not None and opacity.min() < 128 and polarity == "Auto":
        return opacity

    h, w = luma.shape
    border = np.concatenate((luma[0], luma[-1], luma[1:-1, 0], luma[1:-1, -1]))
    background = float(np.median(border))
    # A narrow ramp preserves antialiased boundaries when a solid-color logo
    # is rasterized. Auto handles dark-on-light and light-on-dark artwork.
    values = luma.astype(np.float32)
    if polarity == "Dark marks" or (polarity == "Auto" and background >= 128):
        score = (background-values) / max(1, background)
    else:
        score = (values-background) / max(1, 255-background)
    threshold = contrast / 100
    coverage = np.rint(np.clip((score-threshold) / min(.18, 1-threshold), 0, 1) * 255).astype(np.uint8)
    return coverage if opacity is None else cv2.multiply(coverage, opacity, scale=1/255)


def photo_surface(depth, image, foreground, settings):
    h, w = depth.shape
    scale = min(1, 1600 / max(h, w))
    size = tuple(max(1, round(v*scale)) for v in (w, h))
    sample = depth.astype(np.float32) / 65535
    mask = None if foreground is None else (foreground > 0).astype(np.float32)
    if mask is not None:
        sample *= mask
    values = cv2.resize(sample, size, interpolation=cv2.INTER_AREA)
    del sample
    weights = None if mask is None else cv2.resize(mask, size, interpolation=cv2.INTER_AREA)
    if weights is not None:
        values /= np.maximum(weights, .001)
        valid = weights >= .5
        if not valid.any():
            return depth.copy()
    else:
        valid = slice(None)

    def blur(array, sigma):
        if weights is None:
            return cv2.GaussianBlur(array, (0, 0), sigma)
        blurred = cv2.GaussianBlur(array*weights, (0, 0), sigma)
        return blurred / np.maximum(cv2.GaussianBlur(weights, (0, 0), sigma), .001)

    # Smooth the small ripples at low depth gradients. Where the model found
    # a stronger boundary, retain more of the original depth on both sides.
    amount = settings.smoothing / 100
    sigma = max(.8, min(10, min(size) * .007))
    broad = blur(values, sigma)
    residual = values - broad
    retain = np.clip(np.abs(residual)/.055, 0, 1)
    shaped = values - residual * amount * (1-retain)

    # Levels use the foreground, so distant background values do not consume
    # the contrast available for eyes, noses, and other features.
    low, high = np.percentile(shaped[valid], (2, 98))
    if high - low > .008:
        shaped = np.clip((shaped-low)/(high-low), 0, 1).astype(np.float32)
        gamma = .82 if settings.mode == PORTRAIT else .92
        np.power(shaped, gamma, out=shaped)
        if mask is not None and settings.flat_background:
            # A raised floor separates even the lowest parts of the subject
            # from the unraised backing.
            shaped = shaped*.89 + .10

    if settings.texture:
        gray = cv2.resize(np.array(image.convert("L"), dtype=np.float32) / 255, size,
                          interpolation=cv2.INTER_AREA)
        texture = blur(gray, .8) - blur(gray, max(2.4, sigma*.62))
        lighting = np.abs(blur(gray, max(2.4, sigma*.62)) - blur(gray, max(7, sigma*2)))
        # High-frequency texture is optional, bounded, and suppressed near
        # larger tonal changes such as hard shadows or bright reflections.
        strength = (settings.texture / 100) * .065
        detail = np.clip(texture/.12, -1, 1) * (1-np.clip(lighting/.09, 0, 1))
        shaped += detail * strength

    np.clip(shaped, 0, 1, out=shaped)
    if mask is not None and settings.flat_background:
        # Resize masked heights rather than blending the subject with
        # artificial black pixels right at the cutout boundary.
        coverage = cv2.resize(weights, (w, h), interpolation=cv2.INTER_LINEAR)
        tuned = cv2.resize(shaped*weights, (w, h), interpolation=cv2.INTER_LINEAR)
        tuned /= np.maximum(coverage, .001)
        tuned *= mask
    else:
        tuned = cv2.resize(shaped, (w, h), interpolation=cv2.INTER_LINEAR)
        if mask is not None:
            np.copyto(tuned, depth.astype(np.float32) / 65535, where=mask == 0)
    return np.rint(np.clip(tuned, 0, 1) * 65535).astype(np.uint16)


def make_surface(depth, image, foreground, settings, pixels_per_mm=None):
    if settings.mode == COIN:
        if not np.any(foreground >= 128):
            raise ValueError("No raised marks found. Try lower mark contrast, opposite polarity, or a transparent PNG.")
        weight = profile_weight(foreground, settings.profile, settings.edge_mm * pixels_per_mm)
        return np.rint(weight * 65535).astype(np.uint16)
    return photo_surface(depth, image, foreground, settings)
