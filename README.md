# llm-endpoint-probe

A minimal, production-minded **endpoint health probe** for LLM providers behind an OpenAI-compatible gateway.

If you run an AI gateway that fronts multiple providers (OpenAI, DeepSeek, GLM, MiniMax, ...), you already know the pain: one provider dies silently, your router keeps sending traffic to it, and your users see errors while you find out hours later.

This probe gives you the three signals a real health check needs — **reachability**, **auth+quota**, and **latency+success rate** — and emits one clean JSON report per run. Wire it to a cron job every 5 minutes and you'll never serve a dead endpoint again.

## Why not just ping the models endpoint?

A provider can list models fine and still fail every completion (quota exhausted, auth revoked, upstream 404s). A real check must fire an actual, tiny completion and confirm the response body — not just the HTTP status. This probe does exactly that with `max_tokens: 1`.

## Install

Zero third-party dependencies — the probe uses only the Python 3.8+ standard
library (`urllib`, `json`, `dataclasses`). No `requirements.txt` entries, no
`pip install` of any third-party package beyond the package itself.

```bash
pip install llm-endpoint-probe
```

## Quick start

Define your providers in a JSON config:

```json
{
  "providers": [
    {
      "name": "provider-a",
      "base_url": "https://api.example.com/v1",
      "api_key": "sk-xxx",
      "model": "some-model"
    }
  ]
}
```

Run a probe:

```bash
llm-probe --config providers.json --interval 300
```

Each run prints a JSON report like:

```json
{
  "generated_at": "2026-11-30T03:12:00Z",
  "endpoints": [
    {"name": "provider-a", "ok": true,  "success_rate": 1.0, "p95_latency": 1.42},
    {"name": "provider-b", "ok": false, "success_rate": 0.62, "p95_latency": 8.91,
     "last_error": "HTTP 429"}
  ]
}
```

## Design notes

- **`max_tokens: 1`** — the cheapest possible real completion. Tests the full path: auth, routing, inference, response parsing.
- **Rolling window** — one bad result doesn't flip your router; a configurable streak does.
- **p95 latency, not average** — averages hide tail spikes, and tail spikes are what time out your users.
- **Body check, not just status** — some providers return `200` with an error object in the JSON. This probe requires `choices` in the body before counting a win.

## Use it in code

```python
from llm_endpoint_probe import EndpointProbe, build_report

probe = EndpointProbe("provider-a", "https://api.example.com/v1", "sk-xxx", "some-model")
result = probe.check(timeout=10)
report = build_report([probe])
print(report)
```

## How this fits a bigger system

The probe is the nervous system. On top of it you can build:

- **Model routing** — send easy tasks to fast/cheap models, hard tasks to strong ones, skipping dead endpoints.
- **Automatic failover** — retry on 429/5xx against the next healthy provider with exponential backoff.
- **Run traces** — JSONL logs of every attempt so a failed run can be replayed.

## License

MIT
