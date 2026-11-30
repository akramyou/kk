"""Data model + normalization for scanned places.

Every provider returns raw items; `normalize_place` turns them into a uniform
`Place`, computes a stable id, and validates completeness against requested
filters. Nothing is silently dropped: incomplete items are kept and flagged.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Sequence

_WS = re.compile(r"\s+")
_PHONE_BAD = re.compile(r"[^\d+]")


def _norm_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    value = unicodedata.normalize("NFKC", str(value)).strip()
    value = _WS.sub(" ", value)
    return value or None


def _norm_key(value: Optional[str]) -> str:
    """Lowercase, accent-stripped key for matching/dedup."""
    if not value:
        return ""
    value = unicodedata.normalize("NFKD", str(value))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return _WS.sub(" ", value).strip().lower()


def norm_phone(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = _PHONE_BAD.sub("", value)
    return cleaned or None


def _round_coord(value: Optional[float], ndigits: int = 7) -> Optional[float]:
    if value is None:
        return None
    try:
        return round(float(value), ndigits)
    except (TypeError, ValueError):
        return None


@dataclass
class Place:
    """Uniform representation of a scanned place/business."""

    provider: str
    name: Optional[str] = None
    provider_id: Optional[str] = None
    categories: List[str] = field(default_factory=list)
    address: Optional[str] = None
    street: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    postcode: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    email: Optional[str] = None
    opening_hours: Optional[str] = None
    rating: Optional[float] = None
    reviews_count: Optional[int] = None
    price_level: Optional[str] = None
    url: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)
    # Populated after verification:
    id: Optional[str] = None
    complete: bool = True
    missing_fields: List[str] = field(default_factory=list)
    duplicate_of: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def stable_id(place: Place) -> str:
    """Deterministic id so re-scans and cross-provider duplicates collapse."""
    parts = [
        place.provider or "",
        (place.provider_id or "").strip(),
        _norm_key(place.name),
        _norm_key(place.address),
        "" if place.lat is None else f"{_round_coord(place.lat, 5)}",
        "" if place.lon is None else f"{_round_coord(place.lon, 5)}",
    ]
    raw = "|".join(parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def normalize_place(provider: str, raw: Dict[str, Any]) -> Place:
    """Best-effort mapping from a provider's raw dict into `Place`."""
    raw = raw or {}

    def pick(*keys: str) -> Optional[str]:
        for key in keys:
            if key in raw and raw[key] not in (None, ""):
                return _norm_text(raw[key])
        return None

    categories = raw.get("categories") or raw.get("category") or raw.get("types") or []
    if isinstance(categories, str):
        categories = [categories]
    categories = [c for c in (_norm_text(c) for c in categories) if c]

    lat = raw.get("lat", raw.get("latitude"))
    lon = raw.get("lon", raw.get("longitude", raw.get("lng")))
    # Overture/OSM style nested geometry
    geom = raw.get("geometry") or {}
    if (lat is None or lon is None) and isinstance(geom, dict):
        coords = geom.get("coordinates")
        if isinstance(coords, (list, tuple)) and len(coords) >= 2:
            lon = coords[0] if lon is None else lon
            lat = coords[1] if lat is None else lat
    center = raw.get("center") or raw.get("bounds_center")
    if (lat is None or lon is None) and isinstance(center, dict):
        lat = center.get("lat", lat)
        lon = center.get("lon", center.get("lng", lon))

    address = pick("address", "full_address", "formatted_address", "addr")
    place = Place(
        provider=provider,
        name=pick("name", "title", "display_name"),
        provider_id=pick("provider_id", "id", "osm_id", "feature_id", "place_id", "cid", "google_id"),
        categories=[c for c in categories],
        address=address,
        street=pick("street", "road", "address_street", "street_name"),
        city=pick("city", "town", "village", "locality", "address_city"),
        state=pick("state", "region", "address_state"),
        country=pick("country", "address_country"),
        postcode=pick("postcode", "postal_code", "zip", "zip_code", "address_postcode"),
        lat=_round_coord(lat),
        lon=_round_coord(lon),
        phone=norm_phone(pick("phone", "telephone", "phone_number", "contact_phone")),
        website=pick("website", "web", "homepage", "contact_website"),
        email=pick("email", "contact_email"),
        opening_hours=pick("opening_hours", "hours", "working_hours"),
        rating=_to_float(raw.get("rating", raw.get("average_rating"))),
        reviews_count=_to_int(raw.get("reviews_count", raw.get("user_ratings_total", raw.get("num_reviews")))),
        price_level=pick("price_level", "price"),
        url=pick("url", "google_maps_url", "link"),
        extra={k: v for k, v in raw.items() if k not in _KNOWN_RAW_KEYS},
    )
    place.id = stable_id(place)
    return place


def _to_float(value: Any) -> Optional[float]:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> Optional[int]:
    try:
        if value in (None, ""):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


_KNOWN_RAW_KEYS = {
    "name", "title", "display_name", "provider_id", "id", "osm_id", "feature_id",
    "place_id", "cid", "google_id", "categories", "category", "types", "address",
    "full_address", "formatted_address", "addr", "street", "road", "address_street",
    "street_name", "city", "town", "village", "locality", "address_city", "state",
    "region", "address_state", "country", "address_country", "postcode", "postal_code",
    "zip", "zip_code", "address_postcode", "lat", "latitude", "lon", "longitude",
    "lng", "geometry", "center", "bounds_center", "phone", "telephone", "phone_number",
    "contact_phone", "website", "url", "web", "homepage", "contact_website", "email",
    "contact_email", "opening_hours", "hours", "working_hours", "rating",
    "average_rating", "reviews_count", "user_ratings_total", "num_reviews",
    "price_level", "price", "google_maps_url", "link",
}

# Fields that can be required for "complete" results.
REQUIRABLE_FIELDS: Sequence[str] = (
    "name", "address", "lat", "lon", "phone", "website", "email",
    "opening_hours", "rating", "categories", "city", "country", "postcode",
)


def check_required_fields(place: Place, required: Sequence[str]) -> List[str]:
    """Return list of required fields that are missing/empty."""
    missing: List[str] = []
    for field_name in required:
        value = getattr(place, field_name, None)
        if value is None or value == "" or value == []:
            missing.append(field_name)
    return missing
