"""Secondary S2 diagnostic on fixed transects anchored to the WorldCover 2021 bearing."""

from functools import lru_cache

import numpy as np
from rasterio.warp import transform


@lru_cache(maxsize=2048)
def bearing(lon, lat, epsg, east, north):
    # Rotate local ENU into each granule's UTM axes, including overlap-zone changes.
    v = 1 - 0.00669437999014 * np.sin(np.radians(lat)) ** 2
    deg = 6378137 * np.pi / 180
    end_lon = lon + east * np.sqrt(v) / (deg * np.cos(np.radians(lat)))
    end_lat = lat + north * v**1.5 / (deg * (1 - 0.00669437999014))
    x, y = transform(4326, epsg, [lon, end_lon], [lat, end_lat])
    dx, dy = x[1] - x[0], y[1] - y[0]
    length = np.hypot(dx, dy)
    return dx / length, dy / length


def profile(ndwi, m, ref):
    if ref.status != "land" or not 20 <= ref.signed_m <= 630:
        return {}
    dx, dy = bearing(m["lon"], m["lat"], m["epsg"], ref.east_m, ref.north_m)
    return crossings(ndwi, m, ref.signed_m, dx, dy)


def crossings(ndwi, m, anchor, dx, dy):
    """Require a contiguous land-water transition, no interpolation across masked cells."""
    t = np.arange(-25, 806, 10)
    lateral = np.arange(-20, 21, 10)[:, None]
    x, y = m["xy"]
    a, _, left, _, e, top = m["affine"]
    j = np.floor((x + dx * t - dy * lateral - left) / a).astype(int)
    i = np.floor((y + dy * t + dx * lateral - top) / e).astype(int)
    inside = (i >= 0) & (j >= 0) & (i < ndwi.shape[0]) & (j < ndwi.shape[1])
    sample = np.full(i.shape, np.nan)
    sample[inside] = ndwi[i[inside], j[inside]]
    results = {}
    for level, name in [(0.0, "line_m"), (-0.1, "line_minus_m"), (0.1, "line_plus_m")]:
        land = sample <= level
        wet = sample > level
        ok = (
            land[:, :-6]
            & land[:, 1:-5]
            & land[:, 2:-4]
            & wet[:, 3:-3]
            & wet[:, 4:-2]
            & wet[:, 5:-1]
            & wet[:, 6:]
        )
        at = t[2:-4] + 5
        ok &= (at > 0) & (np.abs(at - anchor) <= 150)
        # Discard lines with several plausible crossings, e.g. bars and spits.
        values = at[ok[ok.sum(axis=1) == 1].nonzero()[1]]
        if name == "line_m":
            results["line_n"] = len(values)
        if len(values) >= 3 and np.ptp(values) <= 40:
            results[name] = float(np.median(values))
    return results
