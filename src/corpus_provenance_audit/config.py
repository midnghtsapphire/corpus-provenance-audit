"""Field-mapping config. TOML or JSON. Every key is optional."""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_FIELDS = {
    "id": "id",
    "volume": "volume",
    "page": "page",
    "label": "label",
    "hash": "hash",
    "text": "text",
    "split": "split",
    "verified": "verified",
}

NULL_LIKE = {"", "n/a", "na", "none", "null", "nil", "unknown", "?", "-", "--", "tbd", "nan", "missing"}


@dataclass
class AuditConfig:
    name: str = "default"
    fields: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_FIELDS))
    # Provenance fields a record should carry, besides the volume/source tag.
    required: list[str] = field(default_factory=lambda: ["page", "label", "hash"])
    # 0 = scan first (for example corpora used in medical or safety-critical work).
    scan_priority: int = 3
    critical_use: bool = False
    # Duplicates
    near_threshold: float = 0.85
    near_min_length: int = 8
    exact_min_length: int = 1
    shingle_size: int = 3
    ignore_punctuation: bool = True
    # Digits, numbers, units
    numeric_fields: list[str] = field(default_factory=list)
    digit_fields: list[str] = field(default_factory=list)
    unit_field: str = ""
    unit_groups: dict[str, list[str]] = field(default_factory=dict)
    # Compare copies
    compare_fields: list[str] = field(default_factory=lambda: ["volume", "page", "label", "hash", "text"])
    # Screening mode
    screen: dict = field(default_factory=dict)

    def col(self, logical: str) -> str:
        """Column name in the input for a logical field. Empty string if unmapped."""
        return self.fields.get(logical, "")


def load_config(path: str | Path | None) -> AuditConfig:
    cfg = AuditConfig()
    if path is None:
        return cfg
    p = Path(path)
    raw = p.read_bytes()
    if p.suffix.lower() == ".json":
        data = json.loads(raw.decode("utf-8"))
    else:
        data = tomllib.loads(raw.decode("utf-8"))
    return config_from_dict(data, default_name=p.stem)


def config_from_dict(data: dict, default_name: str = "custom") -> AuditConfig:
    cfg = AuditConfig(name=str(data.get("name", default_name)))
    for k, v in data.get("fields", {}).items():
        if not isinstance(v, str):
            raise ValueError(f"[fields] '{k}' must be a column name (text). Put list settings above the first [table] in a TOML file.")
        cfg.fields[k] = v
    for key in ("required", "numeric_fields", "digit_fields", "compare_fields"):
        if key in data:
            setattr(cfg, key, [str(x) for x in data[key]])
    ctx = data.get("context", {})
    cfg.critical_use = bool(ctx.get("critical_use", data.get("critical_use", False)))
    cfg.scan_priority = int(ctx.get("scan_priority", 0 if cfg.critical_use else cfg.scan_priority))
    dup = data.get("duplicates", {})
    cfg.near_threshold = float(dup.get("near_threshold", cfg.near_threshold))
    cfg.near_min_length = int(dup.get("near_min_length", cfg.near_min_length))
    cfg.exact_min_length = int(dup.get("exact_min_length", cfg.exact_min_length))
    cfg.shingle_size = int(dup.get("shingle_size", cfg.shingle_size))
    cfg.ignore_punctuation = bool(dup.get("ignore_punctuation", cfg.ignore_punctuation))
    units = data.get("units", {})
    cfg.unit_field = str(units.get("field", ""))
    cfg.unit_groups = {str(k): [str(a) for a in v] for k, v in units.get("groups", {}).items()}
    cfg.screen = dict(data.get("screen", {}))
    return cfg
