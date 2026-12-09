# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from dataclasses import dataclass
import struct

import cv2
import numpy as np

from depth_output import atomic_output


MATERIALS = {
    "Slate": (0.8, 2.0, (151, 160, 173)),
    "Brass": (0.7, 2.0, (222, 178, 87)),
    "Wood": (2.5, 3.0, (200, 150, 97)),
    "Acrylic": (1.5, 2.5, (113, 204, 223)),
    "Aluminum": (0.7, 2.0, (198, 211, 224)),
    "Copper": (0.7, 2.0, (207, 125, 90)),
    "Bronze": (1.0, 2.5, (179, 132, 76)),
    "Stainless steel": (0.5, 2.0, (178, 193, 205)),
    "Titanium": (0.6, 2.0, (147, 159, 173)),
    "Oak": (2.5, 3.0, (192, 145, 86)),
    "Walnut": (2.5, 3.0, (125, 86, 67)),
    "Maple": (2.0, 3.0, (228, 195, 144)),
    "Birch plywood": (1.5, 3.0, (221, 176, 114)),
    "MDF": (2.0, 3.0, (172, 131, 92)),
    "Marble": (1.2, 3.0, (228, 225, 219)),
    "Granite": (0.8, 3.0, (112, 120, 121)),
    "Sandstone": (1.5, 3.0, (212, 169, 119)),
    "Ceramic": (1.2, 2.5, (217, 220, 208)),
    "Glass": (0.5, 2.5, (137, 207, 188)),
    "PLA": (2.0, 2.0, (224, 107, 85)),
    "PETG": (2.0, 2.0, (115, 160, 211)),
    "Resin": (1.5, 2.0, (167, 151, 197)),
}
MESH_QUALITY = {"Fast / Light": 72, "Standard": 150, "Fine detail": 280}


@dataclass(frozen=True)
class MeshSettings:
    size: float
    relief: float
    base: float
    resolution: int
    cut: bool


@dataclass(frozen=True)
class Mesh:
    vertices: np.ndarray
    faces: np.ndarray
    heights: np.ndarray
    cells: np.ndarray
    width: float
    height: float
    base: float

    def triangles(self):
        return self.vertices[self.faces]


def merge_depth(depth, image, foreground, source_mix, invert):
    if source_mix:
        luma = np.asarray(image.convert("L"), dtype=np.uint16) * 257
        merged = cv2.addWeighted(depth, 1 - source_mix, luma, source_mix, 0)
    else:
        merged = depth
    if invert:
        merged = np.subtract(65535, merged, dtype=np.uint16)
    return cv2.copyTo(merged, foreground) if foreground is not None else merged


def subject_bounds(shape, foreground):
    if foreground is not None:
        x, y, width, height = cv2.boundingRect(foreground)
        if width == 0 or height == 0:
            raise ValueError("No foreground was found to cut into a shape.")
        return x, y, width, height
    height, width = shape
    return 0, 0, width, height


def connect_corner_contacts(cells, coverage):
    # Separate or connect diagonal contacts using a whole cell. A shared
    # vertical edge alone would make the STL non-manifold at that corner.
    while True:
        tl, tr = cells[:-1, :-1], cells[:-1, 1:]
        bl, br = cells[1:, :-1], cells[1:, 1:]
        forward = tl & br & ~tr & ~bl
        backward = tr & bl & ~tl & ~br
        if not (forward.any() or backward.any()):
            break
        choose_tr = coverage[:-1, 1:] >= coverage[1:, :-1]
        choose_tl = coverage[:-1, :-1] >= coverage[1:, 1:]
        tr |= forward & choose_tr
        bl |= forward & ~choose_tr
        tl |= backward & choose_tl
        br |= backward & ~choose_tl


def build_mesh(depth, foreground, settings):
    x, y, width, height = subject_bounds(depth.shape, foreground if settings.cut else None)
    region = np.s_[y:y + height, x:x + width]
    long_edge = max(width, height)
    mm_width, mm_height = settings.size * width / long_edge, settings.size * height / long_edge
    nx, ny = (max(1, round(settings.resolution * edge / long_edge)) for edge in (width, height))
    sampled = cv2.resize(depth[region], (nx + 1, ny + 1), interpolation=cv2.INTER_AREA)
    z = settings.base + sampled.astype(np.float32) * (settings.relief / 65535)
    grid_x, grid_y = np.meshgrid(
        np.linspace(-mm_width / 2, mm_width / 2, nx + 1, dtype=np.float32),
        np.linspace(mm_height / 2, -mm_height / 2, ny + 1, dtype=np.float32),
    )
    vertices = np.stack((grid_x, grid_y, z), axis=-1).reshape(-1, 3)
    bottom = vertices.copy()
    bottom[:, 2] = 0
    count = len(vertices)

    if settings.cut:
        coverage = cv2.resize(foreground[region], (nx, ny), interpolation=cv2.INTER_AREA)
        cells = coverage >= 128
        if not cells.any():
            # A very narrow subject can be missed by area averaging on the light grid.
            cells = coverage > 0
        if not cells.any():
            raise ValueError("The foreground is too small for this mesh resolution.")
        connect_corner_contacts(cells, coverage)
    else:
        cells = np.ones((ny, nx), dtype=bool)

    grid = np.arange(count, dtype=np.int32).reshape(ny + 1, nx + 1)
    tl, tr = grid[:-1, :-1], grid[:-1, 1:]
    bl, br = grid[1:, :-1], grid[1:, 1:]
    top = np.concatenate((
        np.column_stack((tl[cells], bl[cells], tr[cells])),
        np.column_stack((tr[cells], bl[cells], br[cells])),
    ))
    faces = [top, top[:, ::-1] + count]
    padded = np.pad(cells, 1)
    for start, end, neighbor in (
        (tr, tl, padded[:-2, 1:-1]),
        (tl, bl, padded[1:-1, :-2]),
        (bl, br, padded[2:, 1:-1]),
        (br, tr, padded[1:-1, 2:]),
    ):
        exposed = cells & ~neighbor
        u, v = start[exposed], end[exposed]
        faces.extend((np.column_stack((u, u + count, v)), np.column_stack((v, u + count, v + count))))
    return Mesh(np.concatenate((vertices, bottom)), np.concatenate(faces), z, cells,
                mm_width, mm_height, settings.base)


def save_stl(mesh, output):
    # Each edge of a closed, consistently wound surface occurs twice with opposite directions.
    edges = np.concatenate((mesh.faces[:, [0, 1]], mesh.faces[:, [1, 2]], mesh.faces[:, [2, 0]]))
    directions = np.where(edges[:, 0] < edges[:, 1], 1, -1)
    edges.sort(axis=1)
    _, inverse, counts = np.unique(edges, axis=0, return_inverse=True, return_counts=True)
    if not np.all(counts == 2) or np.any(np.bincount(inverse, weights=directions)):
        raise ValueError("The relief has open, overlapping, or inconsistently oriented edges.")

    triangles = mesh.triangles()
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    if not np.isfinite(lengths).all() or np.any(lengths == 0):
        raise ValueError("The relief contains invalid triangles. Check the size and base thickness.")
    normals /= lengths
    records = np.zeros(len(triangles), dtype=[
        ("normal", "<f4", (3,)), ("vertices", "<f4", (3, 3)), ("attributes", "<u2"),
    ])
    records["normal"] = normals
    records["vertices"] = triangles
    with atomic_output(output) as temporary:
        with temporary.open("wb") as file:
            file.write(b"KW-DepthmapStudio relief (units: mm)".ljust(80, b"\0"))
            file.write(struct.pack("<I", len(triangles)))
            records.tofile(file)
