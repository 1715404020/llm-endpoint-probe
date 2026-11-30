"""Provider config loading.

Reads a JSON config of provider definitions and turns them into
:class:`EndpointProbe` instances.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Union

from .probe import EndpointProbe


class ConfigError(ValueError):
    """Raised when a provider config file is malformed."""


def load_providers(config: Union[str, Path, Dict[str, Any]]) -> List[EndpointProbe]:
    """Load one or more providers into :class:`EndpointProbe` instances.

    Accepts either a path to a JSON file, an already-parsed dict, or a list of
    provider dicts. Each provider needs ``name``, ``base_url``, ``api_key``,
    and ``model``; ``window``, ``healthy_streak``, and ``unhealthy_streak`` are
    optional.
    """
    if isinstance(config, (str, Path)):
        path = Path(config)
        if not path.exists():
            raise ConfigError(f"Config file not found: {path}")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Config file is not valid JSON: {exc}") from exc
    else:
        raw = config

    if isinstance(raw, dict):
        providers = raw.get("providers")
        if providers is None:
            raise ConfigError("Config dict must contain a 'providers' list.")
    elif isinstance(raw, list):
        providers = raw
    else:
        raise ConfigError("Config must be a dict with 'providers' or a list of providers.")

    if not isinstance(providers, list) or not providers:
        raise ConfigError("'providers' must be a non-empty list.")

    probes: List[EndpointProbe] = []
    for i, item in enumerate(providers):
        if not isinstance(item, dict):
            raise ConfigError(f"Provider #{i} must be a dict.")
        missing = [k for k in ("name", "base_url", "api_key", "model") if not item.get(k)]
        if missing:
            raise ConfigError(f"Provider #{i} is missing required fields: {', '.join(missing)}")
        probes.append(
            EndpointProbe(
                name=item["name"],
                base_url=item["base_url"],
                api_key=item["api_key"],
                model=item["model"],
                window=int(item.get("window", 50)),
                healthy_streak=int(item.get("healthy_streak", 3)),
                unhealthy_streak=int(item.get("unhealthy_streak", 2)),
            )
        )
    return probes
