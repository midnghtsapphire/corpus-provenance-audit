"""Command line: corpus-audit audit | compare | leak | screen."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from .checks import AuditResult, run_audit, run_compare, tier_at_least
from .config import load_config
from .loader import load_records
from .report import write_reports
from . import screen as scr


def _digest(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _inp(path: str, n: int) -> dict[str, str]:
    return {"name": Path(path).name, "sha256": _digest(path), "records": str(n)}


def _finish(res: AuditResult, extra, args) -> int:
    md, cs = write_reports(res, args.out, extra, stem=args.stem)
    allf = list(res.findings) + list(extra or [])
    counts = {t: sum(1 for f in allf if f.tier == t) for t in ("high", "medium", "low", "info")}
    print(f"records {res.n_records}  high {counts['high']}  medium {counts['medium']}  low {counts['low']}")
    print(f"wrote {md}")
    print(f"wrote {cs}")
    if args.fail_on and any(tier_at_least(f.tier, args.fail_on) for f in allf):
        return 1
    return 0


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", help="TOML or JSON field-mapping config")
    p.add_argument("--out", default="audit-out", help="folder for the report files")
    p.add_argument("--stem", default="audit", help="report file name prefix")
    p.add_argument("--fail-on", choices=["high", "medium", "low"], help="exit 1 if a finding at this tier or higher exists")


def cmd_audit(args) -> int:
    cfg = load_config(args.config)
    recs = load_records(args.file)
    res = run_audit(recs, cfg, [_inp(args.file, len(recs))], args.expect_count)
    return _finish(res, None, args)


def cmd_compare(args) -> int:
    cfg = load_config(args.config)
    a, b = load_records(args.file_a), load_records(args.file_b)
    res = run_audit(a, cfg, [_inp(args.file_a, len(a)), _inp(args.file_b, len(b))])
    extra = run_compare(a, b, cfg, Path(args.file_a).name, Path(args.file_b).name)
    return _finish(res, extra, args)


def cmd_leak(args) -> int:
    cfg = load_config(args.config)
    scol = cfg.col("split") or "split"
    cfg.fields["split"] = scol
    train, test = load_records(args.train), load_records(args.test)
    for r in train:
        r[scol] = "train"
    for r in test:
        r[scol] = "test"
    res = run_audit(train + test, cfg, [_inp(args.train, len(train)), _inp(args.test, len(test))])
    return _finish(res, None, args)


def cmd_screen(args) -> int:
    cfg = load_config(args.config)
    sc = cfg.screen
    brief = Path(args.brief).read_text(encoding="utf-8") if args.brief else scr.DEFAULT_BRIEF
    s = scr.ScreenSettings(
        model=args.model or sc.get("model", scr.DEFAULT_MODEL),
        price_in=float(sc.get("price_in", scr.DEFAULT_PRICE_IN)),
        price_out=float(sc.get("price_out", scr.DEFAULT_PRICE_OUT)),
        max_usd=args.max_usd,
        run=args.run,
        confirm_public=args.confirm_public,
        cache_dir=Path(args.cache_dir),
        log_dir=Path(args.log_dir),
        brief=brief,
        priority_terms=tuple(sc.get("priority_terms", [])),
        tier_caps={int(str(k).lower().removeprefix("tier")): float(v) for k, v in {**sc.get("tier_caps", {}), **dict(x.split("=") for x in args.tier_cap)}.items()},
        allow_name_markers=tuple(args.allow_name_marker),
    )
    out = scr.screen([Path(p) for p in args.paths], s)
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / "screen-results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"]))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="corpus-audit", description="Audit a corpus for provenance gaps, duplicates, leaks and format drift.")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="audit one file")
    a.add_argument("file")
    a.add_argument("--expect-count", type=int, help="expected number of records")
    _common(a)
    a.set_defaults(fn=cmd_audit)
    c = sub.add_parser("compare", help="audit one copy and compare it with another copy")
    c.add_argument("file_a")
    c.add_argument("file_b")
    _common(c)
    c.set_defaults(fn=cmd_compare)
    l = sub.add_parser("leak", help="check a train file against a test file")
    l.add_argument("train")
    l.add_argument("test")
    _common(l)
    l.set_defaults(fn=cmd_leak)
    s = sub.add_parser("screen", help="screen public papers with an LLM (dry run unless --run)")
    s.add_argument("paths", nargs="+", help="public text files or folders")
    s.add_argument("--config")
    s.add_argument("--out", default="screen-out")
    s.add_argument("--brief", help="file with your own screening brief")
    s.add_argument("--model")
    s.add_argument("--max-usd", type=float, default=15.0, help="hard spend cap in USD (default 15)")
    s.add_argument("--run", action="store_true", help="really call the API. Without this, nothing is sent")
    s.add_argument("--confirm-public", action="store_true", help="you confirm every input is public")
    s.add_argument("--tier-cap", action="append", default=[], metavar="tier0=5", help="USD sub-cap for a folder named tier0, tier1 ... Tiers run in order. Repeatable")
    s.add_argument("--allow-name-marker", action="append", default=[], metavar="mimic", help="allow a public paper whose file name contains a credentialed-dataset name. Repeatable")
    s.add_argument("--cache-dir", default="screen-cache")
    s.add_argument("--log-dir", default="screen-logs")
    s.set_defaults(fn=cmd_screen)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
