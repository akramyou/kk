"""Small stdlib HTTP client with retry, backoff, and polite rate limiting.

No third-party dependency. Honors provider policies with a real User-Agent,
minimum interval between requests, and exponential backoff on 429/5xx.
This is *not* used to bypass logins, paywalls, or anti-bot protections.
"""
from __future__ import annotations

import gzip
import io
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Optional

DEFAULT_USER_AGENT = (
    "maps-scraper-app/1.0 (+https://example.invalid; contact: you@example.invalid) "
    "Python-urllib"
)


class HttpError(Exception):
    def __init__(self, status: int, url: str, body: str = ""):
        super().__init__(f"HTTP {status} for {url}: {body[:300]}")
        self.status = status
        self.url = url
        self.body = body


@dataclass
class RateLimiter:
    min_interval_s: float = 0.0
    _last: float = 0.0

    def wait(self) -> None:
        if self.min_interval_s <= 0:
            return
        now = time.monotonic()
        delta = now - self._last
        if delta < self.min_interval_s:
            time.sleep(self.min_interval_s - delta)
        self._last = time.monotonic()


class HttpClient:
    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_s: float = 30.0,
        max_retries: int = 3,
        backoff_base_s: float = 1.0,
        rate_limiter: Optional[RateLimiter] = None,
    ):
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self.rate_limiter = rate_limiter or RateLimiter()

    def _request(
        self,
        method: str,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout_s: Optional[float] = None,
    ) -> bytes:
        if params:
            sep = "&" if urllib.parse.urlparse(url).query else "?"
            url = url + sep + urllib.parse.urlencode(params, doseq=True)

        req_headers = {"User-Agent": self.user_agent, "Accept-Encoding": "gzip"}
        if headers:
            req_headers.update(headers)

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            self.rate_limiter.wait()
            req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=timeout_s or self.timeout_s) as resp:
                    body = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                    return body
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace") if exc.fp else ""
                last_exc = HttpError(exc.code, url, body)
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    delay = self._backoff(attempt, retry_after)
                    time.sleep(delay)
                    continue
                raise last_exc from exc
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self._backoff(attempt, None))
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def _backoff(self, attempt: int, retry_after: Optional[str]) -> float:
        if retry_after:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                pass
        base = self.backoff_base_s * (2 ** attempt)
        return base + random.uniform(0, 0.25 * base)

    def get_bytes(self, url: str, **kw: Any) -> bytes:
        return self._request("GET", url, **kw)

    def get_text(self, url: str, **kw: Any) -> str:
        return self.get_bytes(url, **kw).decode("utf-8", "replace")

    def get_json(self, url: str, **kw: Any) -> Any:
        return json.loads(self.get_text(url, **kw))

    def post_form(self, url: str, form: Dict[str, Any], **kw: Any) -> bytes:
        data = urllib.parse.urlencode(form, doseq=True).encode("utf-8")
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        headers.update(kw.pop("headers", {}) or {})
        return self._request("POST", url, data=data, headers=headers, **kw)


def safe_url(url: str) -> str:
    """Redact obvious credentials in a URL for logging."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.username or parsed.password:
        netloc = parsed.hostname or ""
        if parsed.port:
            netloc += f":{parsed.port}"
        parsed = parsed._replace(netloc=netloc)
    return urllib.parse.urlunsplit(parsed)
