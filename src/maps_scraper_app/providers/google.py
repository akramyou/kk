"""Google Maps scraping provider (live, internet-only).

Scrapes *publicly visible* Google Maps search results with no login, no
paywall/anti-bot bypass, polite rate limiting, and retry/backoff. Structure
follows the same public endpoints used by the reference project
https://github.com/gosom/google-maps-scraper (here reimplemented with stronger
precision + completeness verification).

Ethics/legal note: Google's Terms of Service restrict scraping Google Maps.
Use responsibly, at your own risk, and prefer open data (OSM/Overture) where
possible. We never bypass authentication, robots-blocking, or access controls.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from ..core.geo import BoundingBox, tile
from ..core.http import HttpClient, RateLimiter
from ..core.model import Place, normalize_place
from .base import EventSink, Provider, ProviderResult, ScanQuery

BASE_URL = "https://maps.google.com/search"
SEARCH_BATCH_SIZE = 20
DEFAULT_ZOOM = 13.0
VIEWPORT_W = 600
VIEWPORT_H = 800

_PB_TEMPLATE = (
    "!4m12!1m3!1d3826.902183192154!2d{lon}!3d{lat}"
    "!2m3!1f0!2f0!3f0!3m2!1i{vw}!2i{vh}!4f{zoom}!7i{batch}!8i{offset}"
    "!10b1!12m22!1m3!18b1!30b1!34e1!2m3!5m1!6e2!20e3!4b0!10b1!12b1!13b1!16b1!17m1!3e1!20m3!5e2!6b1!14b1!46m1!1b0"
    "!96b1!19m4!2m3!1i360!2i120!4i8"
)


def build_params(query: str, lat: float, lon: float, zoom: float, offset: int, language: str, batch_size: int = SEARCH_BATCH_SIZE) -> Dict[str, str]:
    pb = _PB_TEMPLATE.format(
        lon=round(lon, 4), lat=round(lat, 4),
        vw=VIEWPORT_W, vh=VIEWPORT_H, zoom=round(zoom, 1),
        batch=batch_size, offset=offset,
    )
    return {"tbm": "map", "authuser": "0", "hl": language, "q": query, "pb": pb}


def _nth(arr: Any, *idx: int) -> Any:
    cur = arr
    for i in idx:
        if isinstance(cur, list) and 0 <= i < len(cur):
            cur = cur[i]
        else:
            return None
    return cur


def _nth_str(arr: Any, *idx: int) -> Optional[str]:
    v = _nth(arr, *idx)
    return v if isinstance(v, str) and v else None


def _nth_float(arr: Any, *idx: int) -> Optional[float]:
    v = _nth(arr, *idx)
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _nth_int(arr: Any, *idx: int) -> Optional[int]:
    v = _nth(arr, *idx)
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def parse_opening_hours(business: List[Any]) -> Optional[str]:
    items = _nth(business, 203, 0) or _nth(business, 34, 1) or []
    if not isinstance(items, list):
        return None
    out: List[str] = []
    for item in items:
        if not isinstance(item, list):
            continue
        day = _nth_str(item, 0)
        if not day:
            continue
        slots = _nth(item, 3)
        times: List[str] = []
        if isinstance(slots, list) and slots:
            for slot in slots:
                if isinstance(slot, list) and slot and isinstance(slot[0], str) and slot[0]:
                    times.append(slot[0])
        else:
            t = _nth(item, 1)
            if isinstance(t, list):
                for slot in t:
                    if isinstance(slot, str) and slot:
                        times.append(slot)
                    elif isinstance(slot, list) and slot and isinstance(slot[0], str):
                        times.append(slot[0])
        out.append(f"{day}: {'; '.join(times) if times else 'closed'}")
    return "; ".join(out) or None


def business_to_raw(business: List[Any]) -> Dict[str, Any]:
    full_address = _nth(business, 2) or []
    if isinstance(full_address, list):
        address = ", ".join(str(p) for p in full_address if p)
    else:
        address = str(full_address) if full_address else None
    categories = _nth(business, 13) or []
    if not isinstance(categories, list):
        categories = [categories]
    return {
        "provider_id": _nth_str(business, 78) or _nth_str(business, 10) or _nth_str(business, 0),
        "google_id": _nth_str(business, 0),
        "place_id": _nth_str(business, 78),
        "cid": _nth_str(business, 10),
        "name": _nth_str(business, 11),
        "categories": [c for c in categories if isinstance(c, str)],
        "address": address,
        "lat": _nth_float(business, 9, 2),
        "lon": _nth_float(business, 9, 3),
        "website": _nth_str(business, 7, 0),
        "rating": _nth_float(business, 4, 7),
        "reviews_count": _nth_int(business, 4, 8),
        "phone": (_nth_str(business, 178, 0, 0) or "").replace(" ", "") or None,
        "opening_hours": parse_opening_hours(business),
        "status": _nth_str(business, 203, 1, 4, 0),
        "timezone": _nth_str(business, 30),
    }


def parse_search_results(raw: bytes) -> Tuple[List[Dict[str, Any]], int]:
    """Parse Google Maps 'tbm=map' response -> (raw business dicts, raw_count).

    The response has a leading anti-XSSI line, then a JSON array; results live
    at data[0][1][i][14] for i>=1.
    """
    text = raw.decode("utf-8", "replace")
    nl = text.find("\n")
    if nl != -1:
        text = text[nl + 1:]
    text = text.strip()
    if not text:
        return [], 0
    data = json.loads(text)
    if not isinstance(data, list) or not data:
        return [], 0
    container = data[0]
    if not isinstance(container, list) or len(container) < 2:
        return [], 0
    items = container[1]
    if items is None:
        return [], 0
    if not isinstance(items, list) or len(items) < 2:
        return [], 0
    out: List[Dict[str, Any]] = []
    for item in items[1:]:
        if not isinstance(item, list):
            continue
        business = _nth(item, 14)
        if not isinstance(business, list):
            continue
        out.append(business_to_raw(business))
    return out, len(items) - 1


class GoogleProvider(Provider):
    name = "google"

    def __init__(self, client: Optional[HttpClient] = None, max_depth: int = 1, zoom: float = DEFAULT_ZOOM):
        super().__init__(client or HttpClient(
            rate_limiter=RateLimiter(min_interval_s=1.0),
            max_retries=3,
        ))
        self.max_depth = max(1, max_depth)
        self.zoom = zoom

    def scan(self, query: ScanQuery, emit: EventSink) -> ProviderResult:
        result = ProviderResult(provider=self.name, places=[])
        places: List[Place] = []
        seen = set()

        area = query.bbox
        if area is None and query.lat is not None and query.lon is not None and query.radius_m:
            from ..core.geo import bbox_from_point_radius
            area = bbox_from_point_radius(query.lat, query.lon, query.radius_m)

        # Determine scan centers. With an area we tile it for completeness;
        # each tile is a separate Google query centered on the tile.
        if area is not None:
            tiles = tile(area, max(query.cell_size_m, 1.0))
            centers = [(t.center[0], t.center[1]) for t in tiles]  # (lat, lon)
        elif query.lat is not None and query.lon is not None:
            centers = [(query.lat, query.lon)]
        else:
            centers = [(0.0, 0.0)]  # Google geolocates by IP when no center; still requires internet

        emit({"type": "tiles", "provider": self.name, "count": len(centers)})

        for idx, (clat, clon) in enumerate(centers, 1):
            self._scan_center(query, clat, clon, idx, len(centers), emit, result, places, seen)
            emit({"type": "progress", "provider": self.name, "tile": idx, "of": len(centers), "found": len(places)})
            if query.max_results and len(places) >= query.max_results:
                break

        if query.max_results:
            places = places[: query.max_results]
        result.places = places
        return result

    def _scan_center(
        self,
        query: ScanQuery,
        clat: float,
        clon: float,
        idx: int,
        total: int,
        emit: EventSink,
        result: ProviderResult,
        places: List[Place],
        seen: set,
    ) -> None:
        offset = 0
        for depth in range(self.max_depth):
            params = build_params(query.query, clat, clon, self.zoom, offset, query.language)
            try:
                result.requests_made += 1
                body = self.client.get_bytes(BASE_URL, params=params, timeout_s=45)
                raw_list, raw_count = parse_search_results(body)
            except Exception as exc:  # noqa: BLE001
                result.errors.append(f"google tile {idx} depth {depth}: {exc}")
                emit({"type": "error", "provider": self.name, "message": str(exc), "tile": idx})
                return
            result.raw_count += raw_count
            new_in_batch = 0
            for raw in raw_list:
                p = normalize_place(self.name, raw)
                if not p.name:
                    continue
                if p.id in seen:
                    continue
                seen.add(p.id)
                places.append(p)
                new_in_batch += 1
                emit({"type": "found", "provider": self.name, "place": p.to_dict(), "tile": {"index": idx, "total": total}})
            # Continue pagination only if the batch was full and new items appeared
            if raw_count >= SEARCH_BATCH_SIZE and new_in_batch > 0 and depth + 1 < self.max_depth:
                offset += SEARCH_BATCH_SIZE
                continue
            return
