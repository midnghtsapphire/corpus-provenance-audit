"""The audit checks. Plain functions. No network."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
import dataclasses
from dataclasses import dataclass
from typing import Any

from .config import AuditConfig
from .loader import get, is_null, sval

TIERS = ["high", "medium", "low", "info"]
_RANK = {t: i for i, t in enumerate(TIERS)}


@dataclass
class Finding:
    tier: str
    check: str
    message: str
    record_id: str = ""
    field: str = ""
    detail: dict[str, str] = dataclasses.field(default_factory=dict)


@dataclass
class AuditResult:
    config_name: str
    n_records: int
    findings: list[Finding]
    coverage: dict[str, float]
    summary: dict[str, Any]
    scan_priority: int = 3
    critical_use: bool = False
    inputs: list[dict[str, str]] = dataclasses.field(default_factory=list)

    def counts(self) -> dict[str, int]:
        c = Counter(f.tier for f in self.findings)
        return {t: c.get(t, 0) for t in TIERS}

    def top_tier(self) -> str:
        for t in TIERS[:3]:
            if any(f.tier == t for f in self.findings):
                return t
        return "none"


def tier_at_least(tier: str, floor: str) -> bool:
    return _RANK[tier] <= _RANK[floor]


def bump(tier: str, cfg: AuditConfig) -> str:
    """In a critical-use corpus, medium findings count as high."""
    if cfg.critical_use and tier == "medium":
        return "high"
    return tier


# ---------------------------------------------------------------- helpers

def rid(rec: dict[str, Any], cfg: AuditConfig, index: int) -> str:
    v = sval(get(rec, cfg.col("id")))
    return v if v else f"row{index + 1}"


def normalize_text(s: str, ignore_punct: bool = True) -> str:
    s = unicodedata.normalize("NFKC", s).casefold()
    if ignore_punct:
        s = "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in s)
    return " ".join(s.split())


def normalize_id(s: str) -> str:
    return re.sub(r"[\s\-_./+]", "", unicodedata.normalize("NFKC", s)).casefold()


def id_shape(s: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFKC", s):
        if ch.isalpha():
            c = "A" if ch.isupper() else "a"
        elif ch.isdigit():
            c = "9"
        elif ch.isspace():
            c = "_"
        else:
            c = ch
        if not out or out[-1] != c:
            out.append(c)
    return "".join(out)


def digit_script(ch: str) -> str:
    name = unicodedata.name(ch, "")
    if name.startswith("DIGIT "):
        return "ASCII"
    return name.split(" DIGIT")[0] if " DIGIT" in name else "OTHER"


# ---------------------------------------------------------------- provenance

def check_provenance(records: list[dict], cfg: AuditConfig) -> tuple[list[Finding], dict[str, float], dict[str, Any]]:
    findings: list[Finding] = []
    n = len(records)
    cols = {k: cfg.col(k) for k in ("volume", "page", "label", "hash", "verified")}
    present = Counter()
    volume_only = no_prov = verified_n = 0
    has_verified_col = False
    for i, rec in enumerate(records):
        r = rid(rec, cfg, i)
        got = {k: (not is_null(get(rec, c))) if c else False for k, c in cols.items()}
        for k, ok in got.items():
            if ok:
                present[k] += 1
        if cols["verified"] and get(rec, cols["verified"]) is not None:
            has_verified_col = True
            if str(get(rec, cols["verified"])).strip().casefold() in {"1", "true", "yes", "y", "checked", "verified"}:
                verified_n += 1
        req = [k for k in cfg.required if cols.get(k)]
        if not req:
            continue
        missing = [k for k in req if not got[k]]
        if len(missing) == len(req):
            if got["volume"]:
                volume_only += 1
                findings.append(Finding(bump("high", cfg), "volume_only", "Tied to a volume or source only. No " + ", ".join(req) + ".", r, ",".join(missing)))
            else:
                no_prov += 1
                findings.append(Finding(bump("high", cfg), "no_provenance", "No volume and no " + ", ".join(req) + ".", r, ",".join(missing)))
        elif missing:
            tier = "medium" if len(missing) / len(req) >= 0.5 else "low"
            findings.append(Finding(bump(tier, cfg), "missing_fields", "Missing: " + ", ".join(missing) + ".", r, ",".join(missing)))
    coverage = {k: (present[k] / n if n else 0.0) for k, c in cols.items() if c and k != "verified"}
    summary: dict[str, Any] = {
        "volume_only": volume_only,
        "no_provenance": no_prov,
        "volume_only_share": (volume_only / n) if n else 0.0,
    }
    if has_verified_col:
        coverage["verified"] = verified_n / n if n else 0.0
        summary["verified"] = verified_n
        if n and verified_n / n < 0.10:
            findings.append(Finding(bump("medium", cfg), "low_verification", f"Only {verified_n} of {n} records ({100*verified_n/n:.1f}%) are marked verified against the source."))
    if n and volume_only / n >= 0.5:
        findings.append(Finding("high", "provenance_summary", f"{volume_only} of {n} records ({100*volume_only/n:.0f}%) are tied to a volume or source only."))
    for k, c in cols.items():
        if k in cfg.required and not c:
            findings.append(Finding("info", "unmapped_field", f"Field '{k}' is required but not mapped in the config, so it was not checked."))
    return findings, coverage, summary


# ---------------------------------------------------------------- ids

def check_ids(records: list[dict], cfg: AuditConfig) -> list[Finding]:
    findings: list[Finding] = []
    idcol = cfg.col("id")
    if not idcol:
        return findings
    ids = [(i, sval(get(r, idcol))) for i, r in enumerate(records)]
    ids = [(i, v) for i, v in ids if v]
    by_id: dict[str, list[int]] = defaultdict(list)
    for i, v in ids:
        by_id[v].append(i)
    for v, idxs in by_id.items():
        if len(idxs) > 1:
            texts = {sval(get(records[i], cfg.col("text"))) for i in idxs}
            tier = "high" if len(texts) > 1 else "medium"
            findings.append(Finding(bump(tier, cfg), "duplicate_id", f"Id used {len(idxs)} times" + (" with different content." if len(texts) > 1 else "."), v))
    by_norm: dict[str, set[str]] = defaultdict(set)
    for _, v in ids:
        by_norm[normalize_id(v)].add(v)
    for norm, forms in by_norm.items():
        if len(forms) > 1:
            findings.append(Finding(bump("medium", cfg), "id_form_collision", "Different written forms of one id: " + " | ".join(sorted(forms)), sorted(forms)[0]))
    shapes = Counter(id_shape(v) for _, v in ids)
    if len(shapes) > 1 and ids:
        total = sum(shapes.values())
        top, top_n = shapes.most_common(1)[0]
        for i, v in ids:
            s = id_shape(v)
            if s != top and shapes[s] / total < 0.25:
                findings.append(Finding("low", "id_shape_outlier", f"Id form '{s}' differs from the common form '{top}'.", v, idcol))
    return findings


# ---------------------------------------------------------------- duplicates and leaks

def _shingles(s: str, k: int) -> set[str]:
    if len(s) <= k:
        return {s}
    return {s[i:i + k] for i in range(len(s) - k + 1)}


def _h(s: str, seed: int) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=8, salt=seed.to_bytes(8, "little")).digest(), "little")


def _minhash(sh: set[str], n_perm: int) -> tuple[int, ...]:
    return tuple(min(_h(x, seed) for x in sh) for seed in range(n_perm))


def check_duplicates(records: list[dict], cfg: AuditConfig) -> list[Finding]:
    findings: list[Finding] = []
    tcol, scol = cfg.col("text"), cfg.col("split")
    if not tcol:
        return findings
    items = []
    for i, rec in enumerate(records):
        t = sval(get(rec, tcol))
        if not t:
            continue
        items.append((i, rid(rec, cfg, i), sval(get(rec, scol)) if scol else "", normalize_text(t, cfg.ignore_punctuation)))
    # exact
    groups: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
    for i, r, sp, nt in items:
        if len(nt) >= cfg.exact_min_length:
            groups[nt].append((i, r, sp))
    exact_pairs: set[tuple[int, int]] = set()
    for nt, g in groups.items():
        if len(g) < 2:
            continue
        splits = {sp for _, _, sp in g if sp}
        ids = [r for _, r, _ in g]
        for a in range(len(g)):
            for b in range(a + 1, len(g)):
                exact_pairs.add((g[a][0], g[b][0]))
        if len(splits) > 1:
            findings.append(Finding("high", "leak_exact", f"Same text in splits {', '.join(sorted(splits))}: {len(g)} records.", ids[0], tcol, {"ids": ";".join(ids[:20]), "splits": ",".join(sorted(splits))}))
        else:
            findings.append(Finding(bump("medium", cfg), "duplicate_exact", f"Same text in {len(g)} records.", ids[0], tcol, {"ids": ";".join(ids[:20])}))
    # near
    cand = [(i, r, sp, nt) for i, r, sp, nt in items if len(nt) >= cfg.near_min_length]
    if len(cand) > 1:
        bands, rows = 16, 4
        sets = {i: _shingles(nt, cfg.shingle_size) for i, _, _, nt in cand}
        buckets: dict[tuple, list[int]] = defaultdict(list)
        for i, _, _, _ in cand:
            sig = _minhash(sets[i], bands * rows)
            for b in range(bands):
                buckets[(b, sig[b * rows:(b + 1) * rows])].append(i)
        info = {i: (r, sp) for i, r, sp, _ in cand}
        seen: set[tuple[int, int]] = set()
        for members in buckets.values():
            if len(members) < 2 or len(members) > 200:
                continue
            for a in range(len(members)):
                for b in range(a + 1, len(members)):
                    pair = (min(members[a], members[b]), max(members[a], members[b]))
                    if pair in seen or pair in exact_pairs:
                        continue
                    seen.add(pair)
                    sa, sb = sets[pair[0]], sets[pair[1]]
                    jac = len(sa & sb) / len(sa | sb)
                    if jac >= cfg.near_threshold:
                        (ra, spa), (rb, spb) = info[pair[0]], info[pair[1]]
                        cross = bool(spa and spb and spa != spb)
                        findings.append(Finding(
                            "high" if cross else bump("medium", cfg),
                            "leak_near" if cross else "near_duplicate",
                            f"Near-identical text (similarity {jac:.2f})" + (f" across splits {spa} and {spb}." if cross else "."),
                            ra, tcol, {"other_id": rb, "similarity": f"{jac:.3f}"}))
    return findings


# ---------------------------------------------------------------- digits, numbers, units

_NUM = re.compile(r"^\s*[-+]?\d[\d.,\s\u00a0\u202f]*\s*(?P<unit>[^\d\s.,][^\d]*)?$")


def number_format(s: str) -> str:
    core = re.sub(r"[^\d.,\s\u00a0\u202f]", "", s).strip()
    if re.fullmatch(r"\d+", core):
        return "plain"
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", core):
        return "comma_grouped"
    if re.fullmatch(r"\d{1,3}([ \u00a0\u202f]\d{3})+([.,]\d+)?", core):
        return "space_grouped"
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+", core):
        return "dot_grouped_decimal_comma"
    if re.fullmatch(r"\d+\.\d+", core):
        return "decimal_point"
    if re.fullmatch(r"\d+,\d{1,2}", core):
        return "decimal_comma"
    return "other"


def _unit_key(u: str) -> str:
    u = re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", u)).casefold()
    return u[:-1] if len(u) > 3 and u.endswith("s") else u


def check_formats(records: list[dict], cfg: AuditConfig) -> list[Finding]:
    findings: list[Finding] = []
    # digit scripts
    dfields = cfg.digit_fields or (([cfg.col("text")] if cfg.col("text") else []) + cfg.numeric_fields)
    for fname in dfields:
        per_rec: list[tuple[str, set[str]]] = []
        for i, rec in enumerate(records):
            v = sval(get(rec, fname))
            scripts = {digit_script(ch) for ch in v if ch.isdecimal()}
            per_rec.append((rid(rec, cfg, i), scripts))
        cnt = Counter(s for _, sc in per_rec for s in sc)
        for r, sc in per_rec:
            if len(sc) > 1:
                findings.append(Finding(bump("medium", cfg), "mixed_digits_in_value", "More than one digit form in one value: " + ", ".join(sorted(sc)) + ".", r, fname))
        if len(cnt) > 1:
            top_n = max(cnt.values())
            leaders = [k for k, v in cnt.items() if v == top_n]
            main = "ASCII" if "ASCII" in leaders else sorted(leaders)[0]
            for r, sc in per_rec:
                if len(sc) == 1 and main not in sc:
                    findings.append(Finding(bump("medium", cfg), "digit_form_outlier", f"Uses {next(iter(sc))} digits; most records use {main}.", r, fname))
    # numbers and units
    for fname in cfg.numeric_fields:
        fmts: list[tuple[str, str, str]] = []
        units: list[tuple[str, str]] = []
        for i, rec in enumerate(records):
            v = sval(get(rec, fname))
            if not v:
                continue
            r = rid(rec, cfg, i)
            v_ascii = "".join(str(unicodedata.digit(ch)) if ch.isdecimal() else ch for ch in unicodedata.normalize("NFKC", v))
            m = _NUM.match(v_ascii)
            if not m:
                findings.append(Finding("low", "not_a_number", f"Value does not look like a number: '{v[:30]}'.", r, fname))
                continue
            fmts.append((r, number_format(v_ascii), v_ascii))
            u = (m.group("unit") or "").strip()
            if u:
                units.append((r, u))
        fc = Counter(f for _, f, _ in fmts)
        if len(fc) > 1:
            main = fc.most_common(1)[0][0]
            for r, f, _ in fmts:
                if f != main:
                    findings.append(Finding(bump("medium", cfg), "number_format_mix", f"Number written as {f}; most records use {main}.", r, fname))
        uc: dict[str, set[str]] = defaultdict(set)
        for _, u in units:
            uc[_unit_key(u)].add(u)
        for key, forms in uc.items():
            if len(forms) > 1:
                findings.append(Finding(bump("medium", cfg), "unit_spelling_variants", "Same unit written several ways: " + " | ".join(sorted(forms)), "", fname))
        distinct = {_unit_key(u) for _, u in units}
        if len(distinct) > 1:
            main = Counter(_unit_key(u) for _, u in units).most_common(1)[0][0]
            for r, u in units:
                if _unit_key(u) != main:
                    findings.append(Finding(bump("medium", cfg), "mixed_units", f"Unit '{u}' where most records use '{main}'. Check conversion.", r, fname))
    if cfg.unit_field:
        vals = [(rid(rec, cfg, i), sval(get(rec, cfg.unit_field))) for i, rec in enumerate(records)]
        alias_to = {a.casefold(): canon for canon, al in cfg.unit_groups.items() for a in al + [canon]}
        used: dict[str, set[str]] = defaultdict(set)
        for r, v in vals:
            if v:
                used[alias_to.get(v.casefold(), _unit_key(v))].add(v)
        for key, forms in used.items():
            if len(forms) > 1:
                findings.append(Finding(bump("medium", cfg), "unit_spelling_variants", "Same unit written several ways: " + " | ".join(sorted(forms)), "", cfg.unit_field))
    return findings


# ---------------------------------------------------------------- run

def run_audit(records: list[dict], cfg: AuditConfig, inputs: list[dict[str, str]] | None = None, expect_count: int | None = None) -> AuditResult:
    findings: list[Finding] = []
    f, coverage, summary = check_provenance(records, cfg)
    findings += f
    findings += check_ids(records, cfg)
    findings += check_duplicates(records, cfg)
    findings += check_formats(records, cfg)
    if expect_count is not None and expect_count != len(records):
        findings.append(Finding("high", "record_count_mismatch", f"Expected {expect_count} records, found {len(records)}."))
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    findings.sort(key=lambda x: (order[x.tier], x.check, x.record_id))
    return AuditResult(cfg.name, len(records), findings, coverage, summary, cfg.scan_priority, cfg.critical_use, inputs or [])


def run_compare(a: list[dict], b: list[dict], cfg: AuditConfig, label_a: str = "A", label_b: str = "B") -> list[Finding]:
    """Compare two copies of one corpus."""
    findings: list[Finding] = []
    if len(a) != len(b):
        findings.append(Finding("high", "record_count_mismatch", f"Copy {label_a} has {len(a)} records; copy {label_b} has {len(b)}."))
    vcol = cfg.col("volume")
    if vcol:
        ca = Counter(sval(get(r, vcol)) or "(none)" for r in a)
        cb = Counter(sval(get(r, vcol)) or "(none)" for r in b)
        for k in sorted(set(ca) | set(cb)):
            if ca.get(k, 0) != cb.get(k, 0):
                findings.append(Finding("high", "group_count_mismatch", f"Group '{k}': {ca.get(k, 0)} in {label_a}, {cb.get(k, 0)} in {label_b}.", "", vcol))
    icol = cfg.col("id")
    if not icol:
        return findings
    ma = {sval(get(r, icol)): r for r in a if sval(get(r, icol))}
    mb = {sval(get(r, icol)): r for r in b if sval(get(r, icol))}
    na = {normalize_id(k): k for k in ma}
    nb = {normalize_id(k): k for k in mb}
    for k in sorted(set(ma) - set(mb)):
        nk = normalize_id(k)
        if nk in nb:
            findings.append(Finding(bump("medium", cfg), "id_form_mismatch", f"Id '{k}' in {label_a} appears as '{nb[nk]}' in {label_b}.", k))
        else:
            findings.append(Finding("high", "only_in_one_copy", f"Id only in {label_a}.", k))
    for k in sorted(set(mb) - set(ma)):
        if normalize_id(k) not in na:
            findings.append(Finding("high", "only_in_one_copy", f"Id only in {label_b}.", k))
    for k in sorted(set(ma) & set(mb)):
        for logical in cfg.compare_fields:
            col = cfg.col(logical)
            if not col:
                continue
            va, vb = sval(get(ma[k], col)), sval(get(mb[k], col))
            if logical == "text":
                va, vb = normalize_text(va, False), normalize_text(vb, False)
            if va != vb:
                tier = "medium" if logical == "text" else "high"
                findings.append(Finding(bump(tier, cfg), f"{logical}_mismatch", f"Field '{logical}' differs between {label_a} and {label_b}.", k, col))
    return findings
