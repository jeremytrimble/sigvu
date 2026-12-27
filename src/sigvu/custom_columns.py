"""Pure data model for user-defined annotation table columns (no Qt imports)."""

from __future__ import annotations

import dataclasses
import json
import re
from typing import Any


def resolve_json_path(obj: Any, path: str) -> Any | None:
    """Resolve a dotted path like 'a.b[0].c' against nested dicts/lists.

    Returns None for any missing key, out-of-range index, or type mismatch.
    Keys containing '.' or '[' are not addressable (documented limitation).
    """
    if not path:
        return None
    current = obj
    # split "a.b[0].c" into ["a", "b", "0", "c"] with bracket-aware tokenizing
    tokens = re.findall(r"[^.\[\]]+", path)
    if not tokens:
        return None
    for tok in tokens:
        if isinstance(current, dict):
            if tok not in current:
                return None
            current = current[tok]
        elif isinstance(current, (list, tuple)):
            if not tok.isdigit():
                return None
            idx = int(tok)
            if idx >= len(current):
                return None
            current = current[idx]
        else:
            return None
    return current


@dataclasses.dataclass(frozen=True)
class CustomColumnDef:
    name: str  # column header text chosen by the user
    json_path: str  # path into the annotation JSON, e.g. "metrics.snr_db"

    def value_from_annotation(self, annotation: dict) -> Any | None:
        return resolve_json_path(dict(annotation), self.json_path)


def encode_columns(defs: list[CustomColumnDef]) -> str:
    return json.dumps([dataclasses.asdict(d) for d in defs])


def decode_columns(text: str | None) -> list[CustomColumnDef]:
    if not text:
        return []
    try:
        raw = json.loads(text) if isinstance(text, str) else text
        if not isinstance(raw, list):
            return []
        return [
            CustomColumnDef(name=str(d["name"]), json_path=str(d["json_path"]))
            for d in raw
            if isinstance(d, dict) and "name" in d and "json_path" in d
        ]
    except (ValueError, KeyError, TypeError):
        return []


@dataclasses.dataclass
class ColumnFilter:
    """Per-column filter applied on the proxy's UserRole values."""

    kind: str  # "range" | "values" | "substring"
    min: float | None = None  # range only
    max: float | None = None  # range only
    values: set = dataclasses.field(default_factory=set)  # values only
    exclude: bool = False  # values only: omit instead of keep
    substring: str = ""  # substring only

    def accepts(self, value: Any) -> bool:
        if self.kind == "range":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False
            v = float(value)
            if self.min is not None and v < self.min:
                return False
            if self.max is not None and v > self.max:
                return False
            return True
        elif self.kind == "values":
            s = "" if value is None else str(value)
            inside = s in self.values
            return not inside if self.exclude else inside
        elif self.kind == "substring":
            if not self.substring:
                return True
            s = "" if value is None else str(value)
            return self.substring.lower() in s.lower()
        return True  # unknown kind -> no filtering (fail open)
