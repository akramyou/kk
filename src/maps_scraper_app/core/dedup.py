"""Cross-provider deduplication + completeness verification.

Nothing is silently dropped. Duplicates are *flagged* (`duplicate_of`), not
deleted from raw output, and incomplete items are kept but flagged. Verification
checks requested filters against every result and reconciles counts against any
provider-reported totals.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from .geo import haversine_m
from .model import Place, _norm_key, check_required_fields

COORD_MATCH_M = 75.0  # treat same-name places within 75m as duplicates


def fingerprint(place: Place) -> str:
    name = _norm_key(place.name)
    addr = _norm_key(place.address)
    lat = "" if place.lat is None else f"{round(place.lat, 4)}"
    lon = "" if place.lon is None else f"{round(place.lon, 4)}"
    return f"{name}|{addr}|{lat}|{lon}"


def dedup(places: Sequence[Place]) -> List[Place]:
    """Return places with `duplicate_of` set on cross-provider duplicates.

    Keeps everything; callers can filter `duplicate_of is None`. Within identical
    provider+id we keep the first occurrence.
    """
    seen_exact = {}
    kept: List[Place] = []
    for p in places:
        exact_key = (p.provider, p.provider_id or "", p.id or "")
        if exact_key in seen_exact:
            p.duplicate_of = seen_exact[exact_key].id
            kept.append(p)
            continue
        seen_exact[exact_key] = p

        dup_of = _find_duplicate(p, kept)
        if dup_of is not None:
            p.duplicate_of = dup_of.id
        kept.append(p)
    return kept


def _find_duplicate(p: Place, kept: Sequence[Place]) -> Optional[Place]:
    if not p.name:
        return None
    pkey = _norm_key(p.name)
    for q in kept:
        if q.duplicate_of:
            continue
        if q.provider == p.provider and (q.provider_id or "") == (p.provider_id or ""):
            continue
        if _norm_key(q.name) != pkey:
            continue
        # same name + close coordinates OR same name + same normalized address
        if p.lat is not None and p.lon is not None and q.lat is not None and q.lon is not None:
            if haversine_m(p.lat, p.lon, q.lat, q.lon) <= COORD_MATCH_M:
                return q
        if p.address and q.address and _norm_key(p.address) == _norm_key(q.address):
            return q
    return None


def satisfies(p: Place, *, categories: Sequence[str], required_fields: Sequence[str], min_rating: Optional[float], bbox=None) -> bool:
    if categories:
        haystack = " ".join([_norm_key(c) for c in p.categories] + [_norm_key(p.name or "")])
        if not any(_norm_key(c) in haystack for c in categories):
            return False
    if required_fields and check_required_fields(p, required_fields):
        return False
    if min_rating is not None:
        if p.rating is None or p.rating < min_rating:
            return False
    if bbox is not None:
        if p.lat is None or p.lon is None or not bbox.contains(p.lat, p.lon):
            return False
    return True


def verify_completeness(
    places: Sequence[Place],
    *,
    expected_total: Optional[int],
    categories: Sequence[str],
    required_fields: Sequence[str],
    min_rating: Optional[float],
    bbox=None,
    raw_count: Optional[int] = None,
    requests_made: int = 0,
    provider_errors: Optional[List[str]] = None,
) -> Dict[str, object]:
    """Reconcile counts + verify each result satisfies requirements.

    Returns a verification report; never mutates inputs.
    """
    total = len(places)
    unique = [p for p in places if not p.duplicate_of]
    matching = [p for p in unique if satisfies(p, categories=categories, required_fields=required_fields, min_rating=min_rating, bbox=bbox)]

    unmet: List[Dict[str, object]] = []
    for p in unique:
        missing = check_required_fields(p, required_fields)
        if missing:
            unmet.append({"id": p.id, "name": p.name, "missing": missing})
        if categories:
            haystack = " ".join([_norm_key(c) for c in p.categories] + [_norm_key(p.name or "")])
            if not any(_norm_key(c) in haystack for c in categories):
                unmet.append({"id": p.id, "name": p.name, "category_mismatch": True})

    count_shortfall: Optional[int] = None
    if expected_total is not None:
        count_shortfall = max(0, expected_total - len(unique))

    # scan_complete: nothing missed from providers + no provider errors.
    # complete: scan_complete AND no item fails a requested requirement.
    # (Filtering produces `matching`; scanned-but-not-matching items are kept.)
    scan_complete = count_shortfall in (None, 0) and not (provider_errors or [])
    complete = scan_complete and len(unmet) == 0

    return {
        "total_scanned": total,
        "total_unique": len(unique),
        "total_matching": len(matching),
        "duplicates_flagged": total - len(unique),
        "raw_provider_count": raw_count,
        "requests_made": requests_made,
        "expected_total": expected_total,
        "count_shortfall": count_shortfall,
        "unmet_requirements": unmet,
        "provider_errors": provider_errors or [],
        "scan_complete": scan_complete,
        "all_scanned_match": len(matching) == len(unique),
        "complete": complete,
    }
