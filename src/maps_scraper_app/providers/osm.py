"""OpenStreetMap provider (live, internet-only).

Uses two live OSM services; no offline extracts:
  * Nominatim  - free-text geocoding/search  https://nominatim.openstreetmap.org
  * Overpass   - area/bbox scanning          https://overpass-api.de

Nothing is silently dropped: every named feature in a tile is returned, then
filtered/verified by the scanner against the requested criteria.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from ..core.geo import BoundingBox, tile
from ..core.http import HttpClient, RateLimiter
from ..core.model import Place, normalize_place
from .base import EventSink, Provider, ProviderResult, ScanQuery

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# OSM tag keys that describe a category.
_CATEGORY_TAGS = (
    "amenity", "shop", "tourism", "office", "leisure", "craft",
    "healthcare", "emergency", "shop", "building", "historic", "natural",
    "man_made", "public_transport", "railway", "aeroway", "landuse", "sport",
)

_ADDR_KEYS = (
    "addr:street", "addr:housenumber", "addr:city", "addr:postcode",
    "addr:state", "addr:country", "addr:suburb", "addr:district",
)


def osm_categories(tags: Dict[str, Any]) -> List[str]:
    cats: List[str] = []
    for key in _CATEGORY_TAGS:
        value = tags.get(key)
        if value and isinstance(value, str):
            cats.append(f"{key}={value}" if key not in ("amenity", "shop", "tourism", "office", "leisure", "craft", "healthcare") else value)
    # also split common ';' multi-values
    expanded: List[str] = []
    for c in cats:
        expanded.extend(part.strip() for part in c.split(";") if part.strip())
    return sorted(set(expanded))


def osm_address(tags: Dict[str, Any]) -> Optional[str]:
    parts: List[str] = []
    street = tags.get("addr:street")
    number = tags.get("addr:housenumber")
    if number or street:
        parts.append(" ".join(x for x in (street, number) if x))
    for key in ("addr:suburb", "addr:district", "addr:city", "addr:postcode", "addr:state", "addr:country"):
        value = tags.get(key)
        if value:
            parts.append(str(value))
    return ", ".join(parts) or None


def osm_to_raw(el: Dict[str, Any]) -> Dict[str, Any]:
    tags = el.get("tags", {}) or {}
    lat = el.get("lat")
    lon = el.get("lon")
    center = el.get("center") or {}
    if lat is None:
        lat = center.get("lat")
    if lon is None:
        lon = center.get("lon")

    el_type = el.get("type", "")
    el_id = el.get("id")
    provider_id = f"{el_type}/{el_id}" if el_type and el_id is not None else str(el_id or "")

    phone = tags.get("phone") or tags.get("contact:phone") or tags.get("phone_1")
    website = tags.get("website") or tags.get("contact:website") or tags.get("url")
    email = tags.get("email") or tags.get("contact:email")

    return {
        "provider_id": provider_id,
        "name": tags.get("name") or tags.get("name:en") or tags.get("name:ar"),
        "categories": osm_categories(tags),
        "address": osm_address(tags),
        "street": " ".join(x for x in (tags.get("addr:street"), tags.get("addr:housenumber")) if x) or None,
        "city": tags.get("addr:city"),
        "state": tags.get("addr:state"),
        "country": tags.get("addr:country"),
        "postcode": tags.get("addr:postcode"),
        "lat": lat,
        "lon": lon,
        "phone": phone,
        "website": website,
        "email": email,
        "opening_hours": tags.get("opening_hours"),
        "url": f"https://www.openstreetmap.org/{provider_id}" if provider_id else None,
        # keep all original tags so nothing is lost
        "_osm_tags": tags,
    }


class OsmProvider(Provider):
    name = "osm"

    def __init__(self, client: Optional[HttpClient] = None):
        super().__init__(client or HttpClient(rate_limiter=RateLimiter(min_interval_s=1.0)))
        # Nominatim usage policy requires a contact in User-Agent; we don't send
        # any personal data beyond what the app sends.

    def scan(self, query: ScanQuery, emit: EventSink) -> ProviderResult:
        result = ProviderResult(provider=self.name, places=[])
        places: List[Place] = []
        seen = set()

        def add(raw: Dict[str, Any], tile_info: Optional[dict] = None) -> None:
            p = normalize_place(self.name, raw)
            if not p.name:
                return  # unnamed features can't satisfy name-based requirements; counted in raw_count
            if p.id in seen:
                return
            seen.add(p.id)
            places.append(p)
            emit({"type": "found", "provider": self.name, "place": p.to_dict(), "tile": tile_info})

        # 1) Free-text Nominatim search (live)
        if query.query:
            try:
                params = {
                    "q": query.query,
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "namedetails": 1,
                    "extratags": 1,
                    "limit": 50,
                }
                if query.country_code:
                    params["countrycodes"] = query.country_code
                if query.bbox:
                    b = query.bbox
                    params["viewbox"] = f"{b.min_lon},{b.max_lat},{b.max_lon},{b.min_lat}"
                    params["bounded"] = 1
                result.requests_made += 1
                data = self.client.get_json(NOMINATIM_URL, params=params)
                result.raw_count += len(data)
                for el in data:
                    add(_nominatim_to_raw(el))
            except Exception as exc:  # noqa: BLE001
                result.errors.append(f"nominatim: {exc}")
                emit({"type": "error", "provider": self.name, "message": str(exc)})

        # 2) Overpass area scan in tiles (live) for completeness
        area = query.bbox
        if area is None and query.lat is not None and query.lon is not None and query.radius_m:
            from ..core.geo import bbox_from_point_radius
            area = bbox_from_point_radius(query.lat, query.lon, query.radius_m)

        if area is not None:
            tiles = tile(area, max(query.cell_size_m, 1.0))
            emit({"type": "tiles", "provider": self.name, "count": len(tiles)})
            for idx, t in enumerate(tiles, 1):
                try:
                    result.requests_made += 1
                    elements = self._overpass(t, query.query)
                    result.raw_count += len(elements)
                    for el in elements:
                        add(osm_to_raw(el), {"index": idx, "total": len(tiles)})
                except Exception as exc:  # noqa: BLE001
                    result.errors.append(f"overpass tile {idx}: {exc}")
                    emit({"type": "error", "provider": self.name, "message": str(exc), "tile": idx})
                emit({"type": "progress", "provider": self.name, "tile": idx, "of": len(tiles), "found": len(places)})

        result.places = places
        return result

    def _overpass(self, bbox: BoundingBox, name_query: str) -> List[Dict[str, Any]]:
        s, w, n, e = bbox.min_lat, bbox.min_lon, bbox.max_lat, bbox.max_lon
        if name_query:
            safe = name_query.replace('"', "").replace("'", "")
            name_filter = f'["name"~"{safe}",i]'
        else:
            name_filter = '["name"]'
        ql = (
            "[out:json][timeout:90];"
            "("
            f"nwr{name_filter}({s},{w},{n},{e});"
            ");"
            "out center tags;"
        )
        body = self.client.post_form(OVERPASS_URL, {"data": ql}, timeout_s=120).decode("utf-8", "replace")
        data = json.loads(body)
        return data.get("elements", [])


def _nominatim_to_raw(el: Dict[str, Any]) -> Dict[str, Any]:
    address = el.get("address", {}) or {}
    name = el.get("name") or el.get("display_name", "").split(",")[0]
    provider_id = el.get("osm_type", "") + "/" + str(el.get("osm_id", ""))
    categories = []
    if el.get("category"):
        categories.append(el["category"] + ("=" + el["type"] if el.get("type") else ""))
    return {
        "provider_id": provider_id.strip("/"),
        "name": name,
        "display_name": el.get("display_name"),
        "categories": categories,
        "address": el.get("display_name"),
        "street": " ".join(x for x in (address.get("road"), address.get("house_number")) if x) or None,
        "city": address.get("city") or address.get("town") or address.get("village"),
        "state": address.get("state"),
        "country": address.get("country"),
        "postcode": address.get("postcode"),
        "lat": _to_f(el.get("lat")),
        "lon": _to_f(el.get("lon")),
        "url": f"https://www.openstreetmap.org/{provider_id.strip('/')}",
    }


def _to_f(v: Any) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None
