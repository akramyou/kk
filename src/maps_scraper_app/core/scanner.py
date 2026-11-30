"""Scan orchestration.

Runs selected providers (concurrently - independent work in parallel), merges
results, dedups across providers, applies + verifies requested filters, and
records everything. Emits live events for the UI. Nothing is silently dropped.
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional

from ..providers.base import EventSink, Provider, ProviderResult, ScanQuery
from ..providers.google import GoogleProvider
from ..providers.osm import OsmProvider
from ..providers.overture import OvertureProvider
from .connectivity import require_online
from .dedup import dedup, satisfies, verify_completeness
from .events import EventBus
from .http import HttpClient
from .model import Place, check_required_fields
from .recorder import record_run

PROVIDERS = {
    "osm": OsmProvider,
    "openstreetmap": OsmProvider,
    "overture": OvertureProvider,
    "google": GoogleProvider,
}

DEFAULT_PROVIDERS = ["osm", "overture"]  # open-data first; add "google" for scraping


def build_providers(names: List[str], client: Optional[HttpClient] = None) -> List[Provider]:
    out: List[Provider] = []
    for name in names:
        key = name.strip().lower()
        if key not in PROVIDERS:
            raise ValueError(f"unknown provider '{name}'. available: {sorted(set(PROVIDERS))}")
        # Each provider builds its own rate-limited client; don't share `client`.
        out.append(PROVIDERS[key]())  # type: ignore[call-arg]
    return out


def scan(query: ScanQuery, *, out_dir: Optional[str] = None, bus: Optional[EventBus] = None,
         client: Optional[HttpClient] = None) -> Dict[str, Any]:
    scan_id = uuid.uuid4().hex[:12]
    client = client or HttpClient()
    bus = bus or EventBus()
    emit: EventSink = bus.emit

    started = time.time()
    emit({"type": "start", "scan_id": scan_id, "query": query.query, "providers": query.providers})

    # Internet-only: fail loudly if offline.
    require_online(client)
    emit({"type": "online", "scan_id": scan_id})

    providers = build_providers(query.providers or DEFAULT_PROVIDERS, client)

    provider_results: List[ProviderResult] = []
    errors: List[str] = []
    lock = threading.Lock()

    def run_provider(p: Provider) -> ProviderResult:
        try:
            return p.scan(query, emit)
        except Exception as exc:  # noqa: BLE001
            err = f"{p.name}: {exc}"
            with lock:
                errors.append(err)
            emit({"type": "error", "provider": p.name, "message": str(exc)})
            return ProviderResult(provider=p.name, places=[], errors=[err])

    # Run independent providers concurrently.
    with ThreadPoolExecutor(max_workers=max(1, len(providers))) as pool:
        futures = [pool.submit(run_provider, p) for p in providers]
        for fut in as_completed(futures):
            provider_results.append(fut.result())

    # Merge
    all_places: List[Place] = []
    raw_count = 0
    requests_made = 0
    expected_total = 0
    expected_known = False
    for pr in provider_results:
        all_places.extend(pr.places)
        raw_count += pr.raw_count
        requests_made += pr.requests_made
        errors.extend(pr.errors)
        if pr.expected_total is not None:
            expected_total += pr.expected_total
            expected_known = True

    emit({"type": "merge", "scan_id": scan_id, "scanned": len(all_places), "raw": raw_count})

    # Dedup across providers (flag, don't delete)
    merged = dedup(all_places)
    unique = [p for p in merged if not p.duplicate_of]

    # Flag completeness per place
    for p in merged:
        missing = check_required_fields(p, query.required_fields)
        p.missing_fields = missing
        p.complete = not missing

    # Apply requested filters -> matching subset (nothing removed from `merged`)
    matching = [p for p in unique if satisfies(
        p,
        categories=query.categories,
        required_fields=query.required_fields,
        min_rating=query.min_rating,
        bbox=query.bbox,
    )]
    if query.max_results is not None:
        matching = matching[: query.max_results]

    verification = verify_completeness(
        merged,
        expected_total=expected_total if expected_known else None,
        categories=query.categories,
        required_fields=query.required_fields,
        min_rating=query.min_rating,
        bbox=query.bbox,
        raw_count=raw_count,
        requests_made=requests_made,
        provider_errors=errors,
    )
    verification["matching"] = len(matching)

    run_meta = {
        "scan_id": scan_id,
        "started_unix": started,
        "finished_unix": time.time(),
        "duration_s": round(time.time() - started, 3),
        "query": _query_to_dict(query),
        "providers": query.providers,
        "internet_only": True,
        "offline_packages": False,
        "sources_note": "Only Overture Maps + OpenStreetMap open data and live Google Maps scraping; no offline map packages.",
    }

    artifacts: Dict[str, str] = {}
    if out_dir:
        artifacts = record_run(
            out_dir,
            run_meta=run_meta,
            places=merged,
            verification=verification,
        )

    summary = {
        "scan_id": scan_id,
        "scanned": len(merged),
        "unique": len(unique),
        "matching": len(matching),
        "verification": verification,
        "artifacts": artifacts,
        "run": run_meta,
    }
    emit({"type": "done", **summary})
    return {
        **summary,
        "places": [p.to_dict() for p in merged],
        "matching_places": [p.to_dict() for p in matching],
    }


def _query_to_dict(q: ScanQuery) -> Dict[str, Any]:
    return {
        "query": q.query,
        "providers": q.providers,
        "bbox": q.bbox.as_tuple() if q.bbox else None,
        "lat": q.lat, "lon": q.lon, "radius_m": q.radius_m,
        "categories": q.categories, "required_fields": q.required_fields,
        "min_rating": q.min_rating, "max_results": q.max_results,
        "cell_size_m": q.cell_size_m, "language": q.language, "country_code": q.country_code,
    }
