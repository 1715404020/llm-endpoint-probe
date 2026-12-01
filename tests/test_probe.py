"""Tests for the endpoint probe core and report aggregation."""

import io
import urllib.error
from collections import deque
from unittest.mock import MagicMock, patch

from llm_endpoint_probe import EndpointProbe, build_report
from llm_endpoint_probe.reporter import alert_dead


def _manual_probe(name="p", ok_flags=None, latencies=None):
    """Build a probe whose history is injected directly, bypassing network."""
    probe = EndpointProbe(name=name, base_url="https://example.com/v1", api_key="k", model="m")
    window = probe.window
    probe.history = deque(maxlen=window)
    for i, ok in enumerate(ok_flags or []):
        lat = (latencies or [0.0])[min(i, len(latencies or [0.0]) - 1)]
        probe.history.append((ok, lat))
    # recompute streaks from history
    ok_streak = 0
    bad_streak = 0
    last_error = None
    for ok, _ in probe.history:
        if ok:
            ok_streak += 1
            bad_streak = 0
            last_error = None
        else:
            bad_streak += 1
            ok_streak = 0
            last_error = "injected"
    probe._ok_streak = ok_streak
    probe._unhealthy_streak = bad_streak
    probe._last_error = last_error
    return probe


def test_health_all_ok():
    probe = _manual_probe(ok_flags=[True] * 5)
    h = probe.health()
    assert h["ok"] is True
    assert h["success_rate"] == 1.0
    assert h["p95_latency"] is not None


def test_health_mixed_rate():
    probe = _manual_probe(ok_flags=[True, True, False, True, False])
    h = probe.health()
    assert h["success_rate"] == 0.6


def test_health_requires_healthy_streak():
    # success rate is high but no run of healthy_streak consecutive oks
    probe = _manual_probe(ok_flags=[True, False, True, False, True])
    probe.healthy_streak = 3
    h = probe.health()
    assert h["ok"] is False


def test_report_shape():
    probe = _manual_probe(name="provider-a", ok_flags=[True, True, True])
    report = build_report([probe])
    assert "generated_at" in report
    assert report["endpoints"][0]["name"] == "provider-a"
    assert report["endpoints"][0]["ok"] is True


def test_alert_dead():
    p1 = _manual_probe(name="down", ok_flags=[False, False, False, False])
    p2 = _manual_probe(name="up", ok_flags=[True, True, True])
    report = build_report([p1, p2])
    dead = alert_dead(report, threshold=0.8)
    assert "down" in dead
    assert "up" not in dead


# --- network path tests (urllib.request, mocked) ---


def test_check_200_with_choices():
    probe = EndpointProbe(name="p", base_url="https://example.com/v1", api_key="k", model="m")
    resp = MagicMock()
    resp.status = 200
    resp.read.return_value = b'{"choices": [{"message": {"content": "ok"}}]}'
    resp.__enter__.return_value = resp
    with patch("llm_endpoint_probe.probe.urllib.request.urlopen", return_value=resp):
        result = probe.check()
    assert result.ok is True
    assert result.status == 200
    assert result.error is None


def test_check_200_without_choices():
    probe = EndpointProbe(name="p", base_url="https://example.com/v1", api_key="k", model="m")
    resp = MagicMock()
    resp.status = 200
    resp.read.return_value = b'{"error": "quota exceeded"}'
    resp.__enter__.return_value = resp
    with patch("llm_endpoint_probe.probe.urllib.request.urlopen", return_value=resp):
        result = probe.check()
    assert result.ok is False
    assert result.status == 200
    assert "not valid JSON" not in (result.error or "")
    assert "choices" not in (result.error or "")


def test_check_429_http_error():
    probe = EndpointProbe(name="p", base_url="https://example.com/v1", api_key="k", model="m")
    exc = urllib.error.HTTPError(
        url="https://example.com/v1/chat/completions",
        code=429,
        msg="Too Many Requests",
        hdrs={},
        fp=io.BytesIO(b'{"error": "rate limited"}'),
    )
    with patch("llm_endpoint_probe.probe.urllib.request.urlopen", side_effect=exc):
        result = probe.check()
    assert result.ok is False
    assert result.status == 429
    assert "HTTP 429" in (result.error or "")


def test_check_connection_error():
    probe = EndpointProbe(name="p", base_url="https://example.com/v1", api_key="k", model="m")
    with patch(
        "llm_endpoint_probe.probe.urllib.request.urlopen",
        side_effect=urllib.error.URLError("conn refused"),
    ):
        result = probe.check()
    assert result.ok is False
    assert "URLError" in (result.error or "")
