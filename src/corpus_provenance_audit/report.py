"""Markdown and CSV reports. Record text is never written."""

from __future__ import annotations

import csv
import datetime as dt
from collections import Counter, defaultdict
from pathlib import Path

from .checks import TIERS, AuditResult, Finding

TIER_TEXT = {
    "high": "Fix or explain before anyone relies on this data. No source link, a leak between train and test, or copies that disagree.",
    "medium": "Likely to cause trouble. Partial source links, repeated records, mixed number or unit forms.",
    "low": "Worth a look. Small gaps or odd id forms.",
    "info": "Context only.",
}

CHECK_TEXT = {
    "volume_only": "Record points to a volume or source but not to a page, label or hash.",
    "no_provenance": "Record has no source link at all.",
    "missing_fields": "Some provenance fields are empty.",
    "low_verification": "Very few records were checked against the source.",
    "provenance_summary": "Most of the corpus is linked only to a volume or source.",
    "duplicate_id": "One id used for more than one record.",
    "id_form_collision": "One id written in more than one way.",
    "id_shape_outlier": "An id that does not match the common id form.",
    "leak_exact": "The same text appears in two splits (train/test leak).",
    "leak_near": "Near-identical text appears in two splits (train/test leak).",
    "duplicate_exact": "The same text appears in more than one record.",
    "near_duplicate": "Near-identical text in more than one record.",
    "mixed_digits_in_value": "More than one digit form inside one value.",
    "digit_form_outlier": "A record uses a different digit form from most records.",
    "number_format_mix": "Numbers are written in different formats.",
    "unit_spelling_variants": "One unit is spelled several ways.",
    "mixed_units": "Different units in one field.",
    "not_a_number": "A value in a numeric field is not a number.",
    "record_count_mismatch": "Record counts do not match.",
    "group_count_mismatch": "Counts per volume or group do not match between copies.",
    "only_in_one_copy": "Record exists in only one copy.",
    "id_form_mismatch": "The same record has a different id form in each copy.",
    "unmapped_field": "A field needed for a check is not mapped in the config.",
}


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def build_markdown(res: AuditResult, extra: list[Finding] | None = None, max_examples: int = 8) -> str:
    findings = list(res.findings) + list(extra or [])
    counts = Counter(f.tier for f in findings)
    top = next((t for t in TIERS[:3] if counts.get(t)), "none")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out: list[str] = []
    out.append(f"# Corpus provenance audit: {res.config_name}\n")
    out.append(f"Generated {now}. Records audited: **{res.n_records}**. Highest tier found: **{top}**.\n")
    if res.critical_use:
        out.append("> Priority corpus: marked as used in critical work (for example medical). Medium findings were raised to high.\n")
    if res.inputs:
        out.append("## Inputs\n")
        out.append("| File | SHA-256 (first 16) | Records |")
        out.append("|---|---|---|")
        for i in res.inputs:
            out.append(f"| {i.get('name','')} | {i.get('sha256','')[:16]} | {i.get('records','')} |")
        out.append("")
    out.append("## Risk tiers\n")
    out.append("| Tier | Findings | Meaning |")
    out.append("|---|---|---|")
    for t in TIERS:
        out.append(f"| {t} | {counts.get(t, 0)} | {TIER_TEXT[t]} |")
    out.append("")
    if res.coverage:
        out.append("## Provenance coverage\n")
        out.append("| Field | Records with a value |")
        out.append("|---|---|")
        for k, v in res.coverage.items():
            out.append(f"| {k} | {_pct(v)} |")
        out.append("")
    by_check: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        by_check[f.check].append(f)
    out.append("## Findings by check\n")
    out.append("| Check | Tier | Count | What it means |")
    out.append("|---|---|---|---|")
    rows = sorted(by_check.items(), key=lambda kv: (TIERS.index(min((f.tier for f in kv[1]), key=TIERS.index)), kv[0]))
    for check, fl in rows:
        tier = min((f.tier for f in fl), key=TIERS.index)
        out.append(f"| {check} | {tier} | {len(fl)} | {CHECK_TEXT.get(check, '')} |")
    out.append("")
    if rows:
        out.append("## Examples\n")
        out.append(f"Up to {max_examples} per check. The CSV lists every finding.\n")
        for check, fl in rows:
            out.append(f"### {check}\n")
            for f in fl[:max_examples]:
                who = f"`{f.record_id}` " if f.record_id else ""
                out.append(f"- [{f.tier}] {who}{f.message}")
            if len(fl) > max_examples:
                out.append(f"- ... and {len(fl) - max_examples} more")
            out.append("")
    out.append("## Limits\n")
    out.append("This report flags risk. It does not say a record is wrong. Duplicate checks use normalized text and character n-gram similarity, so very short records can match by chance. A person should review high findings before drawing conclusions. Report text is never copied from your records.\n")
    return "\n".join(out)


def write_reports(res: AuditResult, out_dir: str | Path, extra: list[Finding] | None = None, stem: str = "audit") -> tuple[Path, Path]:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    md = d / f"{stem}-report.md"
    cs = d / f"{stem}-findings.csv"
    md.write_text(build_markdown(res, extra), encoding="utf-8")
    findings = list(res.findings) + list(extra or [])
    with cs.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["tier", "check", "record_id", "field", "message", "detail"])
        for f in findings:
            w.writerow([f.tier, f.check, f.record_id, f.field, f.message, ";".join(f"{k}={v}" for k, v in f.detail.items())])
    return md, cs
