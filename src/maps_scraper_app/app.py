"""Web app: internet-only map + live scanning screen.

stdlib `http.server`; no framework, no offline assets. The map uses Leaflet +
OpenStreetMap tiles from the internet; results stream live over Server-Sent
Events; everything scanned is recorded.

Run: python -m maps_scraper_app serve --port 8000
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from .core.events import EventBus
from .core.geo import BoundingBox
from .core.http import HttpClient
from .core.scanner import DEFAULT_PROVIDERS, scan

WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
SCANS: Dict[str, Dict[str, Any]] = {}
SCANS_LOCK = threading.Lock()


def _make_query(payload: Dict[str, Any]):
    from .providers.base import ScanQuery

    bbox = payload.get("bbox")
    bbox_obj = None
    if bbox:
        try:
            bbox_obj = BoundingBox(
                min_lon=float(bbox["min_lon"]), min_lat=float(bbox["min_lat"]),
                max_lon=float(bbox["max_lon"]), max_lat=float(bbox["max_lat"]),
            )
        except (KeyError, TypeError, ValueError):
            bbox_obj = None

    providers = payload.get("providers") or DEFAULT_PROVIDERS
    if isinstance(providers, str):
        providers = [p.strip() for p in providers.split(",") if p.strip()]

    return ScanQuery(
        query=payload.get("query", "") or "",
        providers=providers,
        bbox=bbox_obj,
        lat=_f(payload.get("lat")),
        lon=_f(payload.get("lon")),
        radius_m=_f(payload.get("radius_m")),
        categories=_list(payload.get("categories")),
        required_fields=_list(payload.get("required_fields")),
        min_rating=_f(payload.get("min_rating")),
        max_results=_i(payload.get("max_results")),
        cell_size_m=_f(payload.get("cell_size_m")) or 1500.0,
        language=payload.get("language", "en") or "en",
        country_code=payload.get("country_code"),
    )


def _f(v: Any) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _i(v: Any) -> Optional[int]:
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _list(v: Any):
    if v is None:
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    return list(v)


class Handler(BaseHTTPRequestHandler):
    server_version = "maps-scraper-app/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter logs
        pass

    # ---- helpers ----
    def _send_json(self, obj: Any, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: str, content_type: str) -> None:
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except FileNotFoundError:
            self._send_json({"error": "not found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", 0) or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    # ---- routing ----
    def do_OPTIONS(self) -> None:  # CORS preflight
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/map", "/index.html"):
            self._send_file(os.path.join(WEB_DIR, "index.html"), "text/html; charset=utf-8")
            return
        if path == "/app.js":
            self._send_file(os.path.join(WEB_DIR, "app.js"), "application/javascript; charset=utf-8")
            return
        if path == "/style.css":
            self._send_file(os.path.join(WEB_DIR, "style.css"), "text/css; charset=utf-8")
            return

        if path == "/api/health":
            self._send_json({"ok": True, "internet_only": True, "time": time.time()})
            return
        if path == "/api/providers":
            self._send_json({"providers": ["osm", "overture", "google"], "default": DEFAULT_PROVIDERS})
            return
        if path == "/api/online":
            client = HttpClient(max_retries=0, timeout_s=10)
            from .core.connectivity import is_online
            self._send_json({"online": is_online(client)})
            return

        if path.startswith("/api/scan/"):
            rest = path[len("/api/scan/"):].strip("/").split("/")
            scan_id = rest[0]
            with SCANS_LOCK:
                scan_rec = SCANS.get(scan_id)
            if not scan_rec:
                self._send_json({"error": "unknown scan"}, 404)
                return
            if len(rest) >= 2 and rest[1] == "events":
                self._stream_events(scan_rec)
                return
            if len(rest) >= 2 and rest[1] == "results":
                self._send_json(scan_rec.get("result", {"status": scan_rec.get("status")}))
                return
            if len(rest) >= 2 and rest[1] in ("results.jsonl", "results.csv", "verification.json", "run.json"):
                self._send_download(scan_rec, rest[1])
                return
            self._send_json({k: v for k, v in scan_rec.items() if k != "bus"})
            return

        self._send_json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/scan":
            payload = self._read_json()
            query = _make_query(payload)
            scan_id = uuid.uuid4().hex[:12]
            bus = EventBus()
            out_dir = payload.get("out_dir") or os.path.join("outputs", scan_id)
            rec = {"scan_id": scan_id, "status": "running", "bus": bus, "result": None, "query": query.query}
            with SCANS_LOCK:
                SCANS[scan_id] = rec

            def worker() -> None:
                try:
                    result = scan(query, out_dir=out_dir, bus=bus, client=HttpClient())
                    rec["result"] = result
                    rec["status"] = "done"
                except Exception as exc:  # noqa: BLE001
                    rec["status"] = "error"
                    rec["error"] = str(exc)
                    bus.emit({"type": "fatal", "message": str(exc)})

            threading.Thread(target=worker, daemon=True).start()
            self._send_json({"scan_id": scan_id, "status": "running", "events": f"/api/scan/{scan_id}/events"})
            return
        self._send_json({"error": "not found"}, 404)

    # ---- SSE ----
    def _stream_events(self, scan_rec: Dict[str, Any]) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        bus: EventBus = scan_rec["bus"]

        def write_event(event: Dict[str, Any]) -> bool:
            try:
                data = json.dumps(event, ensure_ascii=False)
                self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                self.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError):
                return False

        # replay history
        for event in list(bus.history):
            if not write_event(event):
                return
        # stream live until done/fatal
        while True:
            event = bus.get(timeout=1.0)
            if event is None:
                # heartbeat
                try:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    return
                if scan_rec.get("status") in ("done", "error"):
                    return
                continue
            if not write_event(event):
                return
            if event.get("type") in ("done", "fatal"):
                return

    def _send_download(self, scan_rec: Dict[str, Any], name: str) -> None:
        artifacts = (scan_rec.get("result") or {}).get("artifacts", {}) if scan_rec.get("result") else {}
        # artifacts keys differ; locate by filename
        target = None
        for p in artifacts.values():
            if isinstance(p, str) and p.endswith(name):
                target = p
                break
        if not target:
            self._send_json({"error": "artifact not available"}, 404)
            return
        ctype = "application/json" if name.endswith(".json") else ("text/csv" if name.endswith(".csv") else "application/x-ndjson")
        self._send_file(target, ctype)


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    os.makedirs("outputs", exist_ok=True)
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"maps-scraper-app listening on http://{host}:{port}  (internet-only; open / for live map scan)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.shutdown()
