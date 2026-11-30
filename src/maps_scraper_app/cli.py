"""Command-line interface."""
from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from .core.geo import BoundingBox, bbox_from_point_radius
from .core.http import HttpClient
from .core.scanner import DEFAULT_PROVIDERS, scan
from .providers.base import ScanQuery


def _parse_bbox(value: Optional[str]) -> Optional[BoundingBox]:
    if not value:
        return None
    parts = [float(x) for x in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must be min_lon,min_lat,max_lon,max_lat")
    return BoundingBox(min_lon=parts[0], min_lat=parts[1], max_lon=parts[2], max_lat=parts[3])


def _list_arg(value: Optional[str]) -> List[str]:
    if not value:
        return []
    return [x.strip() for x in value.split(",") if x.strip()]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="maps-scraper-app",
        description="Internet-only map scanner: OpenStreetMap + Overture + live Google Maps scraping. "
                    "No offline packages; requires internet. Nothing is left out; results are verified.",
    )
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("scan", help="Run a scan and record results.")
    s.add_argument("query", nargs="?", default="", help="Search text, e.g. 'restaurants'.")
    s.add_argument("--providers", default=",".join(DEFAULT_PROVIDERS),
                   help="comma list: osm,overture,google")
    s.add_argument("--bbox", help="min_lon,min_lat,max_lon,max_lat")
    s.add_argument("--lat", type=float)
    s.add_argument("--lon", type=float)
    s.add_argument("--radius", type=float, dest="radius_m", help="metres around lat/lon")
    s.add_argument("--categories", help="comma list of category substrings required")
    s.add_argument("--require", dest="required_fields", help="comma list: phone,website,email,opening_hours,address,rating,...")
    s.add_argument("--min-rating", type=float)
    s.add_argument("--max-results", type=int, default=None, help="default: no cap (don't leave anything out)")
    s.add_argument("--cell-size", type=float, default=1500.0, help="tile size metres for completeness")
    s.add_argument("--language", default="en")
    s.add_argument("--country", dest="country_code")
    s.add_argument("--out", default="outputs/run", help="output directory for artifacts")
    s.add_argument("--json", action="store_true", help="print full JSON result")

    sv = sub.add_parser("serve", help="Run the live map + scanning web app.")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)

    chk = sub.add_parser("check", help="Check internet connectivity (internet-only app).")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    client = HttpClient()

    if args.command == "serve":
        from .app import serve
        serve(args.host, args.port)
        return 0

    if args.command == "check":
        from .core.connectivity import is_online
        online = is_online(client)
        print(json.dumps({"online": online, "internet_only": True}))
        return 0 if online else 1

    if args.command == "scan" or args.command is None:
        query_str = getattr(args, "query", "") or ""
        bbox = _parse_bbox(getattr(args, "bbox", None))
        lat = getattr(args, "lat", None)
        lon = getattr(args, "lon", None)
        radius = getattr(args, "radius_m", None)
        if bbox is None and lat is not None and lon is not None and radius:
            bbox = bbox_from_point_radius(lat, lon, radius)

        query = ScanQuery(
            query=query_str,
            providers=_list_arg(getattr(args, "providers", ",".join(DEFAULT_PROVIDERS))),
            bbox=bbox,
            lat=lat, lon=lon, radius_m=radius,
            categories=_list_arg(getattr(args, "categories", None)),
            required_fields=_list_arg(getattr(args, "required_fields", None)),
            min_rating=getattr(args, "min_rating", None),
            max_results=getattr(args, "max_results", None),
            cell_size_m=getattr(args, "cell_size", 1500.0),
            language=getattr(args, "language", "en"),
            country_code=getattr(args, "country_code", None),
        )
        result = scan(query, out_dir=getattr(args, "out", "outputs/run"), client=client)
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            v = result["verification"]
            print(json.dumps({
                "scan_id": result["scan_id"],
                "scanned": result["scanned"],
                "unique": result["unique"],
                "matching": result["matching"],
                "complete": v["complete"],
                "count_shortfall": v["count_shortfall"],
                "duplicates_flagged": v["duplicates_flagged"],
                "provider_errors": v["provider_errors"],
                "artifacts": result["artifacts"],
            }, ensure_ascii=False, indent=2))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
