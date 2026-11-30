"""Data recording: persist scan results as JSONL + CSV, plus run/verification metadata.

Every scanned item is recorded; duplicates/incomplete are flagged, not dropped.
"""
from __future__ import annotations

import csv
import json
import os
from typing import Any, Dict, List, Sequence

from .model import Place

CSV_FIELDS = [
    "id", "provider", "provider_id", "name", "categories", "address", "street",
    "city", "state", "country", "postcode", "lat", "lon", "phone", "website",
    "email", "opening_hours", "rating", "reviews_count", "price_level", "url",
    "complete", "missing_fields", "duplicate_of",
]


def write_jsonl(path: str, places: Sequence[Place]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for p in places:
            fh.write(json.dumps(p.to_dict(), ensure_ascii=False) + "\n")


def write_csv(path: str, places: Sequence[Place]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for p in places:
            row: Dict[str, Any] = {}
            data = p.to_dict()
            for key in CSV_FIELDS:
                value = data.get(key)
                if isinstance(value, list):
                    value = "; ".join(str(v) for v in value)
                row[key] = value
            writer.writerow(row)


def write_json(path: str, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)


def record_run(out_dir: str, *, run_meta: Dict[str, Any], places: Sequence[Place], verification: Dict[str, Any]) -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = {
        "results_jsonl": os.path.join(out_dir, "results.jsonl"),
        "results_csv": os.path.join(out_dir, "results.csv"),
        "run_json": os.path.join(out_dir, "run.json"),
        "verification_json": os.path.join(out_dir, "verification.json"),
    }
    write_jsonl(paths["results_jsonl"], places)
    write_csv(paths["results_csv"], places)
    write_json(paths["run_json"], run_meta)
    write_json(paths["verification_json"], verification)
    return paths
