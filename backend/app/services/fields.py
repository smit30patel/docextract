"""Field paths: a flat name for every value in an extraction result.

    {"vendor_name": "Acme", "line_items": [{"amount": 5.0}]}
    -> {"vendor_name": "Acme", "line_items[0].amount": 5.0}

Confidence, validation, corrections and the review UI all key on these paths.
"""

from __future__ import annotations

import re
from typing import Any

_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def flatten(data: Any, prefix: str = "") -> dict[str, Any]:
    """Every leaf value (including None) keyed by its path. Empty lists produce no leaves."""
    out: dict[str, Any] = {}
    if isinstance(data, dict):
        for key, value in data.items():
            out.update(flatten(value, f"{prefix}.{key}" if prefix else key))
    elif isinstance(data, list):
        for i, value in enumerate(data):
            out.update(flatten(value, f"{prefix}[{i}]"))
    else:
        out[prefix] = data
    return out


def parse_path(path: str) -> list[str | int]:
    parts: list[str | int] = []
    for name, index in _TOKEN.findall(path):
        parts.append(int(index) if index else name)
    if not parts:
        raise KeyError(path)
    return parts


def get_path(data: Any, path: str) -> Any:
    node = data
    for part in parse_path(path):
        node = node[part]
    return node


def set_path(data: Any, path: str, value: Any) -> None:
    """Set an existing leaf. Raises KeyError/IndexError for a path that doesn't exist."""
    parts = parse_path(path)
    node = data
    for part in parts[:-1]:
        node = node[part]
    last = parts[-1]
    if isinstance(node, dict) and last not in node:
        raise KeyError(path)
    node[last] = value


def field_name(path: str) -> str:
    """'line_items[3].amount' -> 'amount'"""
    return str(parse_path(path)[-1])
