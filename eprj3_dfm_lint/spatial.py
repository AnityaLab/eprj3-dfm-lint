"""Uniform 2D spatial grid index and exact segment-to-segment Euclidean geometry."""

import math
from collections import defaultdict
from typing import Dict, Iterable, List, Sequence, Tuple


def point_seg_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    l2 = dx * dx + dy * dy
    if l2 == 0.0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
    return (
        min(ax, bx) - 1e-12 <= px <= max(ax, bx) + 1e-12
        and min(ay, by) - 1e-12 <= py <= max(ay, by) + 1e-12
    )


def segments_intersect(
    x1: float, y1: float, x2: float, y2: float,
    x3: float, y3: float, x4: float, y4: float,
) -> bool:
    o1 = _orient(x1, y1, x2, y2, x3, y3)
    o2 = _orient(x1, y1, x2, y2, x4, y4)
    o3 = _orient(x3, y3, x4, y4, x1, y1)
    o4 = _orient(x3, y3, x4, y4, x2, y2)
    if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
        return True
    if abs(o1) <= 1e-12 and _on_segment(x1, y1, x2, y2, x3, y3):
        return True
    if abs(o2) <= 1e-12 and _on_segment(x1, y1, x2, y2, x4, y4):
        return True
    if abs(o3) <= 1e-12 and _on_segment(x3, y3, x4, y4, x1, y1):
        return True
    if abs(o4) <= 1e-12 and _on_segment(x3, y3, x4, y4, x2, y2):
        return True
    return False


def seg_seg_dist(
    x1: float, y1: float, x2: float, y2: float,
    x3: float, y3: float, x4: float, y4: float,
) -> float:
    """Exact minimum Euclidean distance between two 2D line segments."""
    if segments_intersect(x1, y1, x2, y2, x3, y3, x4, y4):
        return 0.0
    return min(
        point_seg_dist(x1, y1, x3, y3, x4, y4),
        point_seg_dist(x2, y2, x3, y3, x4, y4),
        point_seg_dist(x3, y3, x1, y1, x2, y2),
        point_seg_dist(x4, y4, x1, y1, x2, y2),
    )


class SpatialGrid2D:
    """Uniform cell spatial hash for fast near-neighbor PCB trace/pad clearance queries."""

    def __init__(self, cell_size_mm: float = 2.0):
        self.cell_size = cell_size_mm
        self.cells: Dict[Tuple[int, int], List[int]] = defaultdict(list)

    def _cell_range(self, min_x: float, min_y: float, max_x: float, max_y: float, pad: float):
        inv = 1.0 / self.cell_size
        cx0 = int(math.floor((min_x - pad) * inv))
        cy0 = int(math.floor((min_y - pad) * inv))
        cx1 = int(math.floor((max_x + pad) * inv))
        cy1 = int(math.floor((max_y + pad) * inv))
        return cx0, cy0, cx1, cy1

    def insert_bbox(self, idx: int, min_x: float, min_y: float, max_x: float, max_y: float, pad: float = 0.0):
        cx0, cy0, cx1, cy1 = self._cell_range(min_x, min_y, max_x, max_y, pad)
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                self.cells[(cx, cy)].append(idx)

    def candidate_pairs(self) -> Iterable[Tuple[int, int]]:
        seen = set()
        for bucket in self.cells.values():
            n = len(bucket)
            if n < 2:
                continue
            for i in range(n):
                a = bucket[i]
                for j in range(i + 1, n):
                    b = bucket[j]
                    pair = (a, b) if a < b else (b, a)
                    if pair not in seen:
                        seen.add(pair)
                        yield pair
