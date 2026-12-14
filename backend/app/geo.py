from math import asin, cos, radians, sin, sqrt

from app.models import Station


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 2 * r * asin(sqrt(a))


def point_in_polygon(lat: float, lon: float, pts: list[list[float]]) -> bool:
    inside = False
    n = len(pts)
    for i in range(n):
        y1, x1 = pts[i]
        y2, x2 = pts[(i + 1) % n]
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def validate_fence_shape(fence: dict) -> None:
    t = fence.get("type")
    if t == "circle":
        c = fence.get("center")
        if not (isinstance(c, list) and len(c) == 2 and -90 <= c[0] <= 90 and -180 <= c[1] <= 180):
            raise ValueError("circle fence needs center [lat, lon]")
        if not (0 < float(fence.get("radius_m", 0)) <= 50000):
            raise ValueError("radius_m must be between 1 and 50000")
    elif t == "polygon":
        pts = fence.get("coordinates")
        if not (isinstance(pts, list) and len(pts) >= 3 and all(len(p) == 2 for p in pts)):
            raise ValueError("polygon fence needs >= 3 [lat, lon] points")
    else:
        raise ValueError("fence type must be 'circle' or 'polygon'")


def check_fence(station: Station, lat: float, lon: float) -> tuple[bool, float | None]:
    """Returns (inside, distance_to_center_m). A station with no fence cannot validate -> outside."""
    fence = station.geo_fence
    if not fence:
        return False, None
    if fence["type"] == "circle":
        d = haversine_m(fence["center"][0], fence["center"][1], lat, lon)
        return d <= float(fence["radius_m"]), d
    return point_in_polygon(lat, lon, fence["coordinates"]), None
