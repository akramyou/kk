"""Geographic helpers: bounding boxes, distances, and grid tiling.

Tiling matters for completeness: providers cap results per query, so a large
area is split into small tiles and each tile is scanned separately, then merged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterator, List, Tuple

EARTH_RADIUS_M = 6_371_008.8


@dataclass(frozen=True)
class BoundingBox:
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float

    def __post_init__(self) -> None:
        if self.min_lon > self.max_lon or self.min_lat > self.max_lat:
            raise ValueError(f"invalid bounding box: {self}")

    @property
    def width_deg(self) -> float:
        return self.max_lon - self.min_lon

    @property
    def height_deg(self) -> float:
        return self.max_lat - self.min_lat

    @property
    def center(self) -> Tuple[float, float]:
        return ((self.min_lat + self.max_lat) / 2.0, (self.min_lon + self.max_lon) / 2.0)

    def contains(self, lat: float, lon: float) -> bool:
        return self.min_lat <= lat <= self.max_lat and self.min_lon <= lon <= self.max_lon

    def as_tuple(self) -> Tuple[float, float, float, float]:
        """(min_lon, min_lat, max_lon, max_lat) - GeoJSON/Overpass order."""
        return (self.min_lon, self.min_lat, self.max_lon, self.max_lat)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bbox_from_point_radius(lat: float, lon: float, radius_m: float) -> BoundingBox:
    """Approximate bounding box around a point for a given radius in metres."""
    lat_delta = math.degrees(radius_m / EARTH_RADIUS_M)
    lon_denom = max(math.cos(math.radians(lat)), 1e-9)
    lon_delta = math.degrees(radius_m / (EARTH_RADIUS_M * lon_denom))
    return BoundingBox(
        min_lon=lon - lon_delta,
        min_lat=lat - lat_delta,
        max_lon=lon + lon_delta,
        max_lat=lat + lat_delta,
    )


def tile(bbox: BoundingBox, cell_size_m: float) -> List[BoundingBox]:
    """Split `bbox` into a grid of cells ~`cell_size_m` on a side.

    Smaller cells => more requests but higher completeness (providers truncate
    per-query result counts). Order is deterministic row-major.
    """
    if cell_size_m <= 0:
        raise ValueError("cell_size_m must be > 0")
    lat_center = (bbox.min_lat + bbox.max_lat) / 2.0
    meters_per_deg_lat = 111_320.0
    meters_per_deg_lon = max(111_320.0 * math.cos(math.radians(lat_center)), 1e-6)

    lat_step = cell_size_m / meters_per_deg_lat
    lon_step = cell_size_m / meters_per_deg_lon

    tiles: List[BoundingBox] = []
    lat = bbox.min_lat
    # Guard against pathological tiny cells exploding the grid.
    max_tiles = 100_000
    while lat < bbox.max_lat:
        lon = bbox.min_lon
        while lon < bbox.max_lon:
            tiles.append(BoundingBox(
                min_lon=lon,
                min_lat=lat,
                max_lon=min(lon + lon_step, bbox.max_lon),
                max_lat=min(lat + lat_step, bbox.max_lat),
            ))
            lon += lon_step
            if len(tiles) > max_tiles:
                raise ValueError("grid too large; increase cell_size_m or shrink area")
        lat += lat_step
    return tiles


def iter_tiles(bbox: BoundingBox, cell_size_m: float) -> Iterator[BoundingBox]:
    yield from tile(bbox, cell_size_m)
