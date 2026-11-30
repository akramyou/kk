"""Thread-safe live event bus for streaming scan progress to the UI (SSE)."""
from __future__ import annotations

import queue
import threading
from typing import Any, Callable, Dict, List, Optional

EventSink = Callable[[Dict[str, Any]], None]


class EventBus:
    def __init__(self) -> None:
        self._q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._subscribers: List[EventSink] = []
        self._lock = threading.Lock()
        self.history: List[Dict[str, Any]] = []

    def emit(self, event: Dict[str, Any]) -> None:
        with self._lock:
            self.history.append(event)
            subs = list(self._subscribers)
        self._q.put(event)
        for sub in subs:
            try:
                sub(event)
            except Exception:
                pass

    def subscribe(self, sink: EventSink) -> None:
        with self._lock:
            self._subscribers.append(sink)

    def get(self, timeout: float = 1.0) -> Optional[Dict[str, Any]]:
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None
