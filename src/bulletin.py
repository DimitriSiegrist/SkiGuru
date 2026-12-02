"""Reads the avalanche danger level for one point out of the SLF bulletin."""

# Danger levels of the EAWS scale: number, label, background and text colour
LEVELS = {
    "low": (1, "Low", "#ccff66", "#111111"),
    "moderate": (2, "Moderate", "#ffff00", "#111111"),
    "considerable": (3, "Considerable", "#ff9900", "#111111"),
    "high": (4, "High", "#ff0000", "#ffffff"),
    "very_high": (5, "Very high", "#000000", "#ffffff"),
}


def point_in_polygon(lon, lat, ring):
    """Ray casting test for a single ring of coordinates."""
    inside = False
    n = len(ring)
    j = n - 1
    # Count how many edges of the ring a line running east from the point crosses: an odd number means inside
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat):
            crossing = (xj - xi) * (lat - yi) / (yj - yi) + xi
            if lon < crossing:
                inside = not inside
        j = i
    return inside


def find_region(data, lon, lat):
    """Returns the bulletin feature whose polygon contains the point."""
    for feature in data.get("features", []):
        geometry = feature.get("geometry") or {}
        kind = geometry.get("type")
        coordinates = geometry.get("coordinates") or []

        # A region is one polygon or several of them
        if kind == "Polygon":
            polygons = [coordinates]
        elif kind == "MultiPolygon":
            polygons = coordinates
        else:
            continue

        # Only the outer ring of each polygon is tested
        for polygon in polygons:
            if polygon and point_in_polygon(lon, lat, polygon[0]):
                return feature
    return None


def highest_level(feature):
    """Highest danger level listed for this region."""
    found = []
    for rating in feature.get("properties", {}).get("dangerRatings") or []:
        value = rating.get("mainValue")
        if value in LEVELS:
            found.append(LEVELS[value])
    if not found:
        return None
    return max(found, key=lambda s: s[0])


def danger_level(bulletin, lon, lat):
    """Highest danger level and the name of the region at a point. (None, None) if the bulletin has nothing there."""
    if bulletin is None:
        return None, None
    # The bulletin comes from outside, so anything unexpected in it counts as no bulletin
    try:
        feature = find_region(bulletin, float(lon), float(lat))
        if feature is None:
            return None, None
        regions = feature.get("properties", {}).get("regions") or []
        return highest_level(feature), regions[0].get("name") if regions else None
    except Exception:
        return None, None