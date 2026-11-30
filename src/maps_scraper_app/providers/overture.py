"""Overture Maps provider (live, internet-only).

Queries Overture Maps Foundation's open datasets directly over the internet
with DuckDB. No offline package is bundled; a live connection is required.

Parquet file locations are resolved live from Overture's STAC catalog, so no
S3 listing / wrong host is needed. We read explicit HTTPS objects (AWS or
Azure mirror). Source restriction: ONLY Overture open data.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from ..core.geo import BoundingBox, tile
from ..core.http import HttpClient
from ..core.model import Place, normalize_place
from .base import EventSink, Provider, ProviderResult, ScanQuery

STAC_ROOT = os.environ.get("OVERTURE_STAC_URL", "https://stac.overturemaps.org/catalog.json")
# Optional explicit parquet location override (HTTPS/S3/glob or local path):
OVERTURE_PLACES_PATH = os.environ.get("OVERTURE_PLACES_PATH", "")
OVERTURE_RELEASE = os.environ.get("OVERTURE_RELEASE", "")
OVERTURE_CLOUD = os.environ.get("OVERTURE_CLOUD", "auto")  # auto|azure|aws
OVERTURE_REGION = os.environ.get("OVERTURE_S3_REGION", "us-west-2")
OVERTURE_S3_HTTPS_BASE = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com"
OVERTURE_AZURE_BASE = "https://overturemapswestus2.blob.core.windows.net"
OVERTURE_S3_BASE = "s3://overturemaps-us-west-2"


def _stac_root(client: HttpClient) -> Dict[str, Any]:
    return client.get_json(STAC_ROOT, timeout_s=15)


def _discover_latest_release(client: HttpClient) -> Optional[str]:
    try:
        catalog = _stac_root(client)
    except Exception:
        return None
    if catalog.get("latest"):
        return str(catalog["latest"])
    ids: List[str] = []
    for link in catalog.get("links", []):
        if link.get("rel") != "child" or not link.get("href"):
            continue
        href = link["href"].rstrip("/")
        last = href.split("/")[-1]
        if last.endswith(".json") and "/" in href:
            last = href.split("/")[-2]
        if last and last != "catalog.json":
            ids.append(last)
    return sorted(ids)[-1] if ids else None


def _stac_base(root: str) -> str:
    # root: https://stac.overturemaps.org/catalog.json
    if root.endswith("/catalog.json"):
        return root[: -len("/catalog.json")]
    return root.rstrip("/")


def _pick_asset_href(asset_obj: Dict[str, Any]) -> Optional[str]:
    """Choose an HTTPS href, preferring the requested cloud mirror."""
    candidates: List[str] = []
    cloud = OVERTURE_CLOUD.lower()

    def collect(o: Any) -> None:
        if isinstance(o, dict):
            h = o.get("href")
            if isinstance(h, str):
                candidates.append(h)
            for v in o.values():
                collect(v)
        elif isinstance(o, list):
            for v in o:
                collect(v)

    collect(asset_obj)
    https = [c for c in candidates if c.startswith("http")]
    azure = [c for c in https if "azure" in c or "blob.core.windows.net" in c]
    aws = [c for c in https if "amazonaws.com" in c]
    if cloud == "azure" and azure:
        return azure[0]
    if cloud == "aws" and aws:
        return aws[0]
    # auto: prefer azure mirror, then any https, then s3
    if azure:
        return azure[0]
    if https:
        return https[0]
    s3 = [c for c in candidates if c.startswith("s3://")]
    return s3[0] if s3 else None


def _resolve_places_files(client: HttpClient) -> List[str]:
    if OVERTURE_PLACES_PATH:
        return [OVERTURE_PLACES_PATH]
    release = OVERTURE_RELEASE or _discover_latest_release(client) or "2026-11-18.0"
    base = _stac_base(STAC_ROOT)
    collection_url = f"{base}/{release}/places/place/collection.json"
    collection = client.get_json(collection_url, timeout_s=30)
    item_links = [l for l in collection.get("links", []) if l.get("rel") == "item" and l.get("href")]
    files: List[str] = []
    for link in item_links:
        href = link["href"]
        if not href.startswith("http"):
            href = collection_url.rsplit("/", 1)[0] + "/" + href.lstrip("./")
        try:
            item = client.get_json(href, timeout_s=30)
        except Exception:
            continue
        assets = item.get("assets", {})
        # asset key "aws"/"azure" or nested; pick first data parquet
        chosen = None
        for key in ("azure", "aws", "data", "parquet"):
            if key in assets:
                chosen = _pick_asset_href(assets[key])
                if chosen:
                    break
        if not chosen:
            for asset in assets.values():
                chosen = _pick_asset_href(asset)
                if chosen:
                    break
        if chosen and chosen.endswith(".parquet"):
            files.append(chosen)
    if not files:
        # Fallback glob on proper HTTPS base
        files = [f"{OVERTURE_AZURE_BASE}/release/{release}/theme=places/type=place/*"]
    return files


class OvertureProvider(Provider):
    name = "overture"

    def scan(self, query: ScanQuery, emit: EventSink) -> ProviderResult:
        result = ProviderResult(provider=self.name, places=[])
        try:
            import duckdb  # noqa: WPS433 (optional dependency)
        except ImportError as exc:
            result.errors.append("duckdb not installed; pip install duckdb")
            emit({"type": "error", "provider": self.name, "message": result.errors[-1]})
            raise RuntimeError(result.errors[-1]) from exc

        area = query.bbox
        if area is None and query.lat is not None and query.lon is not None and query.radius_m:
            from ..core.geo import bbox_from_point_radius
            area = bbox_from_point_radius(query.lat, query.lon, query.radius_m)

        try:
            files = _resolve_places_files(self.client)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"resolve overture source: {exc}")
            emit({"type": "error", "provider": self.name, "message": str(exc)})
            raise RuntimeError(result.errors[-1]) from exc

        con = duckdb.connect(database=":memory:")
        try:
            self._setup(con)
            tiles = tile(area, max(query.cell_size_m, 1.0)) if area else [None]
            seen = set()
            places: List[Place] = []
            emit({"type": "tiles", "provider": self.name, "count": len(tiles), "files": len(files)})
            for idx, t in enumerate(tiles, 1):
                sql, params = self._build_sql(files, query, t)
                try:
                    result.requests_made += 1
                    rows = con.execute(sql, params).fetchall()
                    cols = [d[0] for d in con.description]
                    result.raw_count += len(rows)
                    for row in rows:
                        raw = self._row_to_raw(dict(zip(cols, row)))
                        p = normalize_place(self.name, raw)
                        if not p.name or p.id in seen:
                            continue
                        seen.add(p.id)
                        places.append(p)
                        emit({"type": "found", "provider": self.name, "place": p.to_dict(), "tile": {"index": idx, "total": len(tiles)}})
                except Exception as exc:  # noqa: BLE001
                    result.errors.append(f"overture tile {idx}: {exc}")
                    emit({"type": "error", "provider": self.name, "message": str(exc), "tile": idx})
                emit({"type": "progress", "provider": self.name, "tile": idx, "of": len(tiles), "found": len(places)})
            result.places = places
        finally:
            con.close()
        return result

    def _setup(self, con: Any) -> None:
        con.execute("INSTALL httpfs; LOAD httpfs;")
        con.execute("INSTALL spatial; LOAD spatial;")
        con.execute(f"SET s3_region='{OVERTURE_REGION}';")
        try:
            con.execute(f"CREATE SECRET overture (TYPE S3, REGION '{OVERTURE_REGION}');")
        except Exception:
            pass

    def _build_sql(self, files: List[str], query: ScanQuery, t: Optional[BoundingBox]):
        sql = (
            "SELECT id, names, basic_category, taxonomy, addresses, phones, websites, emails, bbox, confidence, "
            "ST_X(geometry) AS lon, ST_Y(geometry) AS lat "
            "FROM read_parquet(?, hive_partitioning=1) "
        )
        params: List[Any] = [files]
        clauses: List[str] = []
        if t is not None:
            clauses.append("(bbox.xmin <= ? AND bbox.xmax >= ? AND bbox.ymin <= ? AND bbox.ymax >= ?)")
            params.extend([t.max_lon, t.min_lon, t.max_lat, t.min_lat])
        if query.query:
            q = query.query.replace("'", "''")
            clauses.append("(names.primary ILIKE ? OR lower(CAST(names AS VARCHAR)) LIKE ?)")
            params.append(f"%{q}%")
            params.append(f"%{q.lower()}%")
        if clauses:
            sql += "WHERE " + " AND ".join(clauses)
        sql += " LIMIT 1000000"
        return sql, params

    def _row_to_raw(self, row: Dict[str, Any]) -> Dict[str, Any]:
        names = row.get("names") or {}
        name = None
        if isinstance(names, dict):
            name = names.get("primary")
            if not name and isinstance(names.get("common"), dict):
                name = names["common"].get("en")
        categories = _extract_categories(row)
        addresses = row.get("addresses") or []
        address = street = city = country = postcode = state = None
        if isinstance(addresses, list) and addresses:
            a = addresses[0] or {}
            street = a.get("freeform")
            city = a.get("locality")
            country = a.get("country")
            postcode = a.get("postcode")
            state = a.get("region")
            address = ", ".join(x for x in (a.get("freeform"), a.get("locality"), a.get("postcode"), a.get("region"), a.get("country")) if x)
        lat = row.get("lat")
        lon = row.get("lon")
        bbox = row.get("bbox") or {}
        if lat is None and isinstance(bbox, dict):
            lat = _mid(bbox.get("ymin"), bbox.get("ymax"))
        if lon is None and isinstance(bbox, dict):
            lon = _mid(bbox.get("xmin"), bbox.get("xmax"))

        def first(v: Any) -> Optional[str]:
            if isinstance(v, list) and v:
                return str(v[0])
            return str(v) if v else None

        return {
            "provider_id": row.get("id"),
            "name": name,
            "categories": categories,
            "address": address,
            "street": street,
            "city": city,
            "state": state,
            "country": country,
            "postcode": postcode,
            "lat": lat,
            "lon": lon,
            "phone": first(row.get("phones")),
            "website": first(row.get("websites")),
            "email": first(row.get("emails")),
            "_confidence": row.get("confidence"),
        }


def _extract_categories(row: Dict[str, Any]) -> List[str]:
    """Categories from Overture basic_category + taxonomy (+ legacy `categories`)."""
    out: List[str] = []

    def add(v: Any) -> None:
        if isinstance(v, str) and v:
            out.append(v)

    add(row.get("basic_category"))

    # legacy `categories` struct/list
    legacy = row.get("categories")
    if isinstance(legacy, dict):
        add(legacy.get("primary"))
        for alt in (legacy.get("alternate") or legacy.get("alternates") or []):
            add(alt)
    elif isinstance(legacy, list):
        for c in legacy:
            add(c)

    tax = row.get("taxonomy") or {}
    if isinstance(tax, dict):
        add(tax.get("primary"))
        for alt in (tax.get("alternates") or []):
            add(alt)
        for h in (tax.get("hierarchy") or []):
            add(h)

    # de-dup, drop empties, keep order
    seen = set()
    result: List[str] = []
    for c in out:
        if c and c not in seen:
            seen.add(c)
            result.append(c)
    return result


def _mid(a: Any, b: Any) -> Optional[float]:
    try:
        if a is None or b is None:
            return None
        return (float(a) + float(b)) / 2.0
    except (TypeError, ValueError):
        return None
