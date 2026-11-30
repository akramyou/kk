"""Provider interface."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from ..core.geo import BoundingBox
from ..core.http import HttpClient
from ..core.model import Place

# Called with a dict event payload; used for live UI progress.
EventSink = Callable[[Dict[str, Any]], None]


@dataclass
class ScanQuery:
    """What to look for."""

    query: str = ""
    providers: List[str] = field(default_factory=lambda: ["osm", "overture", "google"])
    bbox: Optional[BoundingBox] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    radius_m: Optional[float] = None
    categories: List[str] = field(default_factory=list)        # required category substrings
    required_fields: List[str] = field(default_factory=list)  # e.g. ["phone","website"]
    min_rating: Optional[float] = None
    max_results: Optional[int] = None                         # None = no cap (don't leave anything out)
    cell_size_m: float = 1500.0                               # tiling size for completeness
    language: str = "en"
    country_code: Optional[str] = None


@dataclass
class ProviderResult:
    provider: str
    places: List[Place]
    raw_count: int = 0
    expected_total: Optional[int] = None   # provider-reported total, if any
    requests_made: int = 0
    errors: List[str] = field(default_factory=list)


class Provider:
    name = "base"

    def __init__(self, client: Optional[HttpClient] = None):
        self.client = client or HttpClient()

    def scan(self, query: ScanQuery, emit: EventSink) -> ProviderResult:  # pragma: no cover - interface
        raise NotImplementedError
