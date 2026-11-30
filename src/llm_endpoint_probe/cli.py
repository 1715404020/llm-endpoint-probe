"""Command-line entry point for llm-endpoint-probe.

Run a one-shot probe:

    llm-probe --config providers.json

Or loop with a fixed interval (seconds):

    llm-probe --config providers.json --interval 300
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import List, Optional

from .config import ConfigError, load_providers
from .reporter import alert_dead, build_report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llm-probe",
        description="Probe LLM endpoint health and print a JSON report.",
    )
    parser.add_argument("--config", required=True, help="Path to a JSON provider config.")
    parser.add_argument(
        "--interval",
        type=float,
        default=0.0,
        help="If > 0, keep probing on this interval (seconds). Default: one-shot.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-check request timeout in seconds (default: 10).",
    )
    parser.add_argument(
        "--alert-threshold",
        type=float,
        default=0.8,
        help="Success-rate below which a down endpoint is flagged for alerting (default: 0.8).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional path to also write the JSON report to a file.",
    )
    return parser


def _run_once(probes, timeout: float, threshold: float, output: Optional[str]) -> dict:
    for probe in probes:
        probe.check(timeout=timeout)
    report = build_report(probes)

    dead = alert_dead(report, threshold)
    if dead:
        report["alerts"] = dead

    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if output:
        with open(output, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        probes = load_providers(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    if args.interval > 0:
        while True:
            _run_once(probes, args.timeout, args.alert_threshold, args.output)
            if args.output:
                print(f"[llm-probe] report written to {args.output}", file=sys.stderr)
            time.sleep(args.interval)
    else:
        _run_once(probes, args.timeout, args.alert_threshold, args.output)

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
