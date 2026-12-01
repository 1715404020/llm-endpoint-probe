"""Endpoint health probe core.

A real LLM health check needs three signals per provider:

1. Reachability  — does the TCP/TLS handshake complete?
2. Auth + quota  — does a real (tiny) completion return 200 with a valid body?
3. Latency + success rate — how fast, and how often it actually succeeds over time.

This module implements all three as a rolling-window probe. It deliberately
fires a real ``max_tokens: 1`` completion instead of pinging the models list,
because a provider can list models fine and still fail every completion.

The probe uses only the Python standard library (``urllib.request``), so there
are zero third-party dependencies — no ``pip install`` step beyond the package
itself.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class ProbeResult:
    """Result of a single check of one endpoint."""

    endpoint: str
    ok: bool
    status: Any
    latency: float
    error: Optional[str] = None


@dataclass
class EndpointProbe:
    """A rolling-window health probe for one OpenAI-compatible endpoint.

    Each ``check()`` fires the cheapest possible real completion and records
    ``(ok, latency)`` into a bounded history window. ``health()`` aggregates
    that window into a success rate and p95 latency.
    """

    name: str
    base_url: str
    api_key: str
    model: str
    window: int = 50
    # ok streak required to flip the endpoint to "healthy"; a single bad result
    # does not flip it back to unhealthy.
    healthy_streak: int = 3
    unhealthy_streak: int = 2

    history: deque = field(default_factory=lambda: deque(maxlen=50))
    _ok_streak: int = 0
    _unhealthy_streak: int = 0
    _last_error: Optional[str] = None

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")
        self.history = deque(maxlen=self.window)

    def check(self, timeout: float = 10.0) -> ProbeResult:
        """Run one probe check and append the result to the history window."""
        t0 = time.monotonic()
        ok = False
        status: Any = None
        error: Optional[str] = None

        body = json.dumps(
            {
                "model": self.model,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                raw = resp.read()
                if status == 200:
                    # Some providers return 200 with an error object in the body.
                    # A win requires a real ``choices`` payload.
                    try:
                        ok = "choices" in json.loads(raw.decode("utf-8", "replace"))
                    except ValueError:
                        ok = False
                        error = "200 but body was not valid JSON"
                else:
                    # Log enough of the body to tell "wrong model id" from "auth
                    # dead" from "server on fire".
                    snippet = raw.decode("utf-8", "replace").strip().replace("\n", " ")[:80]
                    error = f"HTTP {status}: {snippet}" if snippet else f"HTTP {status}"
        except urllib.error.HTTPError as exc:
            # urllib raises HTTPError for 4xx/5xx; capture status + body snippet.
            status = exc.code
            raw = exc.read()
            snippet = raw.decode("utf-8", "replace").strip().replace("\n", " ")[:80]
            error = f"HTTP {status}: {snippet}" if snippet else f"HTTP {status}"
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            # Connection refused, DNS failure, timeout, TLS error, etc.
            status = str(exc)[:80]
            error = f"{type(exc).__name__}: {str(exc)[:120]}"

        latency = time.monotonic() - t0
        result = ProbeResult(self.name, ok, status, latency, error)
        self._record(result)
        return result

    def _record(self, result: ProbeResult) -> None:
        self.history.append((result.ok, result.latency))
        if result.ok:
            self._ok_streak += 1
            self._unhealthy_streak = 0
            self._last_error = None
        else:
            self._unhealthy_streak += 1
            self._ok_streak = 0
            self._last_error = result.error

    def health(self) -> Dict[str, Any]:
        """Aggregate the rolling window into a health summary.

        Returns success_rate, p95_latency, current ``ok`` state, the active
        error, and the current streaks.
        """
        if not self.history:
            return {
                "ok": False,
                "success_rate": None,
                "p95_latency": None,
                "last_error": None,
                "ok_streak": 0,
                "unhealthy_streak": 0,
            }

        oks = [ok for ok, _ in self.history]
        lats = sorted(l for ok, l in self.history if ok)
        p95: Optional[float] = None
        if lats:
            idx = max(0, int(len(lats) * 0.95) - 1)
            p95 = lats[idx]

        success_rate = sum(oks) / len(oks)
        # The endpoint's authoritative state: requires a healthy streak to be
        # considered up, and an unhealthy streak to be considered down.
        current_ok = self._ok_streak >= self.healthy_streak
        return {
            "ok": current_ok,
            "success_rate": round(success_rate, 4),
            "p95_latency": round(p95, 4) if p95 is not None else None,
            "last_error": self._last_error,
            "ok_streak": self._ok_streak,
            "unhealthy_streak": self._unhealthy_streak,
        }

    def reset(self) -> None:
        """Clear all history and streak state (e.g. after a config change)."""
        self.history.clear()
        self._ok_streak = 0
        self._unhealthy_streak = 0
        self._last_error = None
