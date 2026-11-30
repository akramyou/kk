"""Internet-only enforcement.

This app intentionally has NO offline mode and ships NO offline map/data
packages. Everything (map tiles, search, scraping, Overture) requires a live
internet connection. `require_online()` fails loudly otherwise.
"""
from __future__ import annotations

from typing import List

from .http import HttpClient

# Lightweight reachability probes for the providers we rely on.
DEFAULT_PROBES: List[str] = [
    "https://www.google.com/robots.txt",
    "https://nominatim.openstreetmap.org/status",
    "https://tile.openstreetmap.org/0/0/0.png",
    "https://stac.overturemaps.org/catalog.json",
]


class OfflineError(RuntimeError):
    """Raised when no live internet connection is available."""


def is_online(client: HttpClient, probes: List[str] | None = None) -> bool:
    for url in (probes or DEFAULT_PROBES):
        try:
            client.get_bytes(url, timeout_s=10)
            return True
        except Exception:
            continue
    return False


def require_online(client: HttpClient, probes: List[str] | None = None) -> None:
    """Raise OfflineError unless at least one probe succeeds.

    Note: a single reachable probe is enough to start; individual providers
    surface their own errors if *their* endpoint is unreachable.
    """
    if not is_online(client, probes):
        raise OfflineError(
            "No live internet connection detected. This app is internet-only: "
            "no offline map packages are bundled. Connect to the internet and retry."
        )
