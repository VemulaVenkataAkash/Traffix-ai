"""Polygon ROI detection zone & stop-line utilities.

Designed for Indian roads with irregular lane discipline — does NOT assume vehicles
stay neatly inside marked lanes. Uses configurable normalized polygon zones (0..1).
"""

from typing import Sequence


def point_in_polygon(x: float, y: float, polygon: Sequence[Sequence[float]]) -> bool:
    """Ray-casting point-in-polygon check for normalized coordinates."""
    n = len(polygon)
    if n < 3:
        return True  # No valid polygon configured -> treat full frame as active
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i][0]), float(polygon[i][1])
        xj, yj = float(polygon[j][0]), float(polygon[j][1])
        intersects = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def bbox_anchor_point(bbox: Sequence[float]) -> tuple[float, float]:
    """Bottom-center anchor point of bbox [x1, y1, x2, y2] (ground contact point)."""
    x1, y1, x2, y2 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    return ((x1 + x2) * 0.5, y2)


def is_bbox_in_roi(bbox: Sequence[float], polygon: Sequence[Sequence[float]]) -> bool:
    """Check whether a vehicle's ground-contact point lies inside the ROI polygon."""
    cx, cy = bbox_anchor_point(bbox)
    return point_in_polygon(cx, cy, polygon)


def polygon_area(polygon: Sequence[Sequence[float]]) -> float:
    """Shoelace formula area of a polygon."""
    n = len(polygon)
    if n < 3:
        return 1.0
    area = 0.0
    for i in range(n):
        x1, y1 = float(polygon[i][0]), float(polygon[i][1])
        x2, y2 = float(polygon[(i + 1) % n][0]), float(polygon[(i + 1) % n][1])
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def crossed_stop_line(
    prev_anchor: tuple[float, float],
    curr_anchor: tuple[float, float],
    stop_line: Sequence[Sequence[float]],
) -> bool:
    """Detect whether a tracked vehicle moved across the configured stop line segment."""
    if len(stop_line) < 2:
        return False

    def _ccw(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
        return (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0])

    s1 = (float(stop_line[0][0]), float(stop_line[0][1]))
    s2 = (float(stop_line[1][0]), float(stop_line[1][1]))
    return (_ccw(prev_anchor, s1, s2) != _ccw(curr_anchor, s1, s2)) and (
        _ccw(prev_anchor, curr_anchor, s1) != _ccw(prev_anchor, curr_anchor, s2)
    )


def estimate_bbox_occupancy_pct(
    bboxes: Sequence[Sequence[float]],
    roi_polygon: Sequence[Sequence[float]],
    grid_res: int = 32,
) -> float:
    """Estimate ROI surface occupancy via discrete grid sampling (handles overlap properly).

    Avoids double-counting overlapping bounding boxes in dense Indian mixed traffic.
    """
    if not bboxes:
        return 0.0
    roi_cells = 0
    occupied_cells = 0
    for gx in range(grid_res):
        x = (gx + 0.5) / grid_res
        for gy in range(grid_res):
            y = (gy + 0.5) / grid_res
            if not point_in_polygon(x, y, roi_polygon):
                continue
            roi_cells += 1
            for b in bboxes:
                if float(b[0]) <= x <= float(b[2]) and float(b[1]) <= y <= float(b[3]):
                    occupied_cells += 1
                    break
    if roi_cells == 0:
        return 0.0
    return round(min(100.0, (occupied_cells / roi_cells) * 100.0), 1)
