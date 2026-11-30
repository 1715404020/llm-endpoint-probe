"""Report aggregation for endpoint probes.

Turns a list of :class:`EndpointProbe` results into one clean JSON-able
report — the single document a cron job, webhook, or dashboard should read.
"""

from __future__ import annotations

import datetime as _dt
from typing import TYPE_CHECKING, Any, Dict, Iterable, List

if TYPE_CHECKING:  # pragma: no cover
    from .probe import EndpointProbe


def _utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_report(probes: Iterable["EndpointProbe"]) -> Dict[str, Any]:
    """Build a JSON-able health report from one or more probes.

    Each endpoint entry carries its name, current ``ok`` state, success rate
    and p95 latency from the rolling window, plus the most recent error when
    the endpoint is down.
    """
    endpoints: List[Dict[str, Any]] = []
    for probe in probes:
        health = probe.health()
        entry: Dict[str, Any] = {
            "name": probe.name,
            "ok": health["ok"],
            "success_rate": health["success_rate"],
            "p95_latency": health["p95_latency"],
        }
        if health["last_error"]:
            entry["last_error"] = health["last_error"]
        endpoints.append(entry)

    return {
        "generated_at": _utc_now_iso(),
        "endpoints": endpoints,
    }


def alert_dead(report: Dict[str, Any], threshold: float = 0.8) -> List[str]:
    """Return the names of endpoints that should trigger an alert.

    An endpoint alerts when its ``success_rate`` is below ``threshold`` and it
    is currently not ok. Handy for pushing to a webhook.
    """
    dead: List[str] = []
    for entry in report.get("endpoints", []):
        rate = entry.get("success_rate")
        if rate is not None and rate < threshold and not entry.get("ok", False):
            dead.append(entry["name"])
    return dead
