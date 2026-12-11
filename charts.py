"""Hand-drawn chart geometry. No plotting library: the templates draw the SVG."""
from __future__ import annotations


def _bounds(values: list[float], zero: bool = False) -> tuple[float, float]:
    hi = max(values) if values else 1.0
    lo = min(values) if values else 0.0
    if zero or lo <= 0:
        return 0.0, hi if hi > 0 else 1.0
    span = max(hi - lo, 1e-9)
    return lo - span * 0.42, hi + span * 0.12


def _points(values: list[float], left: float, right: float, top: float, bottom: float,
            lo: float, hi: float) -> list[tuple[float, float]]:
    span = max(hi - lo, 1e-9)
    count = len(values)
    points = []
    for i, value in enumerate(values):
        x = left + (right - left) * i / (count - 1) if count > 1 else (left + right) / 2
        y = bottom - (bottom - top) * ((value - lo) / span)
        points.append((round(x, 2), round(y, 2)))
    return points


def smooth_path(points: list[tuple[float, float]]) -> str:
    """A gentle cardinal spline. Falls back to straight segments for 2 points."""
    if not points:
        return ""
    if len(points) == 2:
        return f"M{points[0][0]},{points[0][1]}L{points[1][0]},{points[1][1]}"
    d = [f"M{points[0][0]},{points[0][1]}"]
    tension = 0.16
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2
        c1x = p1[0] + (p2[0] - p0[0]) * tension
        c1y = p1[1] + (p2[1] - p0[1]) * tension
        c2x = p2[0] - (p3[0] - p1[0]) * tension
        c2y = p2[1] - (p3[1] - p1[1]) * tension
        d.append(f"C{round(c1x, 2)},{round(c1y, 2)} {round(c2x, 2)},{round(c2y, 2)} "
                 f"{p2[0]},{p2[1]}")
    return "".join(d)


def line_chart(values: list[float], labels: list[str], width: float = 720, height: float = 210,
               pad_top: float = 26, pad_bottom: float = 26, zero: bool = False,
               gutter: float = 46) -> dict:
    """Single series. A left gutter holds the scale, so labels never sit on the line."""
    if not values:
        return {"width": width, "height": height, "points": [], "path": "", "area": "",
                "peak": None, "last": None, "ticks": [], "baseline": height - pad_bottom,
                "max": 0, "min": 0, "first_label": "", "last_label": ""}
    top = pad_top
    bottom = height - pad_bottom
    lo, hi = _bounds(values, zero)
    points = _points(values, gutter, width, top, bottom, lo, hi)
    path = smooth_path(points)
    area = path + f"L{points[-1][0]},{bottom}L{points[0][0]},{bottom}Z"
    highest = max(values)
    top_index = values.index(highest)
    mid = (lo + hi) / 2
    mid_y = bottom - (bottom - top) * ((mid - lo) / max(hi - lo, 1e-9))
    return {
        "width": width,
        "height": height,
        "gutter": gutter,
        "points": [
            {"x": p[0], "y": p[1], "value": v, "label": labels[i] if i < len(labels) else ""}
            for i, (p, v) in enumerate(zip(points, values))
        ],
        "path": path,
        "area": area,
        "peak": {"x": points[top_index][0], "y": points[top_index][1], "value": highest,
                 "label": labels[top_index] if labels else ""},
        "last": {"x": points[-1][0], "y": points[-1][1], "value": values[-1],
                 "label": labels[-1] if labels else ""},
        "ticks": [{"value": mid, "y": round(mid_y, 2)}],
        "baseline": bottom,
        "max": highest,
        "min": min(values),
        "first_label": labels[0] if labels else "",
        "last_label": labels[-1] if labels else "",
    }


def sparkline(values: list[float], width: float = 132, height: float = 30) -> dict:
    """Compact 90-day shape for an outlet row."""
    if not values:
        return {"width": width, "height": height, "path": "", "area": "", "last": None,
                "min": 0, "max": 0, "baseline": height}
    lo, hi = _bounds(values)
    points = _points(values, 0, width, 3, height - 1, lo, hi)
    path = smooth_path(points)
    area = path + f"L{points[-1][0]},{height}L{points[0][0]},{height}Z"
    return {
        "width": width,
        "height": height,
        "path": path,
        "area": area,
        "last": {"x": points[-1][0], "y": points[-1][1], "value": values[-1]},
        "min": min(values),
        "max": max(values),
        "peak": {"x": points[values.index(max(values))][0],
                 "y": points[values.index(max(values))][1], "value": max(values)},
        "baseline": height,
    }


def bar_width(value: float, maximum: float) -> float:
    if maximum <= 0:
        return 0.0
    return round(max(0.0, value) / maximum * 100, 2)
