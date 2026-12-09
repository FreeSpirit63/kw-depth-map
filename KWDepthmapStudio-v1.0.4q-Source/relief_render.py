# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import numpy as np


PALETTE = np.array(((52, 64, 155), (27, 173, 185), (248, 215, 85), (224, 79, 57)))
LIGHT = np.array((-0.72, 0.38, 0.58), dtype=np.float32)


def unit(vectors):
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


def surface_normals(vertices, faces, top_count, vertex_count):
    triangles = vertices[faces]
    face_normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    top_faces = faces[:top_count]
    smooth = np.zeros((vertex_count, 3), dtype=np.float32)
    for corner in top_faces.T:
        np.add.at(smooth, corner, face_normals[:top_count])
    normals = np.repeat(unit(face_normals)[:, None, :], 3, axis=1)
    # Keep the backing and cut walls crisp; only blend normals across the relief surface.
    normals[:top_count] = unit(smooth)[top_faces]
    return face_normals, normals


def barycentric(points, xy):
    a, b, c = xy[:, 0], xy[:, 1], xy[:, 2]
    u, v, offset = b - a, c - a, points - a
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    b_weight = (offset[:, 0] * v[:, 1] - offset[:, 1] * v[:, 0]) / area
    c_weight = (u[:, 0] * offset[:, 1] - u[:, 1] * offset[:, 0]) / area
    return np.column_stack((1 - b_weight - c_weight, b_weight, c_weight)), np.abs(area)


def visible_pixels(triangles, width, height):
    xy = triangles[:, :, :2]
    low = np.maximum(np.floor(xy.min(axis=1)).astype(np.int32), 0)
    high = np.minimum(np.ceil(xy.max(axis=1)).astype(np.int32), (width - 1, height - 1))
    box = high - low + 1
    edges = xy[:, 1:] - xy[:, :1]
    area = edges[:, 0, 0] * edges[:, 1, 1] - edges[:, 0, 1] * edges[:, 1, 0]
    valid = np.flatnonzero((box > 0).all(axis=1) & (np.abs(area) > 1e-5))
    if not valid.size:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)
    counts = np.prod(box[valid], axis=1)
    ends = np.cumsum(counts)
    buffer = np.full(width * height, -1, dtype=np.int64)
    z = triangles[:, :, 2]
    z_min = z.min()
    z_scale = 1_000_000 / max(0.001, float(z.max() - z_min))
    shift = len(triangles).bit_length()
    start = 0
    while start < len(valid):
        consumed = ends[start - 1] if start else 0
        end = max(start + 1, int(np.searchsorted(ends, consumed + 180_000, side="right")))
        faces = np.repeat(valid[start:end], counts[start:end])
        offset = np.arange(len(faces)) - np.repeat(
            ends[start:end] - counts[start:end] - consumed, counts[start:end]
        )
        x = low[faces, 0] + offset % box[faces, 0]
        y = low[faces, 1] + offset // box[faces, 0]
        points = np.column_stack((x, y)).astype(np.float32) + 0.5
        weights, _ = barycentric(points, xy[faces])
        inside = (weights >= -1e-5).all(axis=1)
        faces, weights = faces[inside], weights[inside]
        depth = ((z[faces] - z_min) * weights).sum(axis=1) * z_scale
        depth = np.rint(np.clip(depth, 0, 1_000_000)).astype(np.int64)
        # Store depth and triangle ID together so an occluded wire never shows through.
        np.maximum.at(buffer, y[inside] * width + x[inside], (depth << shift) | faces)
        start = end
    pixels = np.flatnonzero(buffer >= 0)
    return pixels, buffer[pixels] & ((1 << shift) - 1)


def render_surface(triangles, normals, heights, size, color, background, mode):
    width, height = size
    frame = np.empty((height, width, 3), dtype=np.uint8)
    frame[:] = background
    pixels, faces = visible_pixels(triangles, width, height)
    if not len(pixels):
        return frame
    xy = triangles[faces, :, :2]
    points = np.column_stack((pixels % width, pixels // width)).astype(np.float32) + 0.5
    weights, areas = barycentric(points, xy)
    if mode == "Height colors":
        levels = np.clip((weights * heights[faces]).sum(axis=1) * 3, 0, 3)
        colors = np.column_stack([np.interp(levels, (0, 1, 2, 3), channel) for channel in PALETTE.T])
    else:
        directions = unit((normals[faces] * weights[:, :, None]).sum(axis=1))
        diffuse = np.maximum(0, directions @ LIGHT)
        fill = np.maximum(0, directions @ np.array((0.58, -0.38, 0.64), dtype=np.float32))
        highlight = np.maximum(0, directions @ unit(LIGHT + (0, 0, 1))) ** 24
        colors = (0.23 + 0.82 * diffuse + 0.18 * fill)[:, None] * color + highlight[:, None] * 25
        if mode == "Wireframe":
            opposite_edges = xy[:, (2, 0, 1)] - xy[:, (1, 2, 0)]
            distances = weights * areas[:, None] / np.maximum(np.linalg.norm(opposite_edges, axis=2), 1e-5)
            opacity = 0.57 * np.clip((0.85 - distances.min(axis=1)) / 0.85, 0, 1)
            colors = colors * (1 - opacity[:, None]) + np.array((24, 33, 49)) * opacity[:, None]
    frame.reshape(-1, 3)[pixels] = np.clip(colors, 0, 255).astype(np.uint8)
    return frame
