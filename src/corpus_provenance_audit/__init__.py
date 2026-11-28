"""Audit a corpus or dataset for provenance gaps and related data problems."""

from .config import AuditConfig, load_config
from .loader import load_records
from .checks import Finding, TIERS, run_audit, run_compare
from .report import write_reports

__version__ = "0.1.0"
__all__ = [
    "AuditConfig",
    "Finding",
    "TIERS",
    "load_config",
    "load_records",
    "run_audit",
    "run_compare",
    "write_reports",
]
