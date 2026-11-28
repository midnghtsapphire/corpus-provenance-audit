"""Read CSV, JSON or JSONL into a list of flat-ish dict records."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .config import NULL_LIKE


def _strip_comments(lines: list[str]) -> list[str]:
    return [ln for ln in lines if not ln.lstrip().startswith("#")]


def load_records(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    suffix = p.suffix.lower()
    text = p.read_text(encoding="utf-8-sig")
    if suffix == ".csv" or suffix == ".tsv":
        lines = _strip_comments(text.splitlines())
        delim = "\t" if suffix == ".tsv" else ","
        return [dict(r) for r in csv.DictReader(lines, delimiter=delim)]
    if suffix in (".jsonl", ".ndjson"):
        out = []
        for ln in _strip_comments(text.splitlines()):
            if ln.strip():
                out.append(json.loads(ln))
        return out
    if suffix == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            for key in ("records", "data", "items", "rows"):
                if isinstance(data.get(key), list):
                    return data[key]
            # {id: record}
            if all(isinstance(v, dict) for v in data.values()):
                return [{"id": k, **v} if "id" not in v else v for k, v in data.items()]
            raise ValueError("JSON object has no records list")
        return data
    raise ValueError(f"Unsupported file type: {suffix} (use .csv, .tsv, .json, .jsonl)")


def get(record: dict[str, Any], column: str) -> Any:
    """Read a column. Dotted names reach into nested JSON."""
    if not column:
        return None
    if column in record:
        return record[column]
    cur: Any = record
    for part in column.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def is_null(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and value != value:
        return True
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return str(value).strip().casefold() in NULL_LIKE


def sval(value: Any) -> str:
    return "" if is_null(value) else str(value).strip()
