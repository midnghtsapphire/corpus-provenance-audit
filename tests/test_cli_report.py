"""CLI and report tests. SYNTHETIC example data only."""

import csv
import json

from corpus_provenance_audit.cli import main


def test_audit_writes_markdown_and_csv(tmp_path, copy_a, sample_config, capsys):
    rc = main(["audit", str(copy_a), "--config", str(sample_config), "--out", str(tmp_path)])
    assert rc == 0
    md = (tmp_path / "audit-report.md").read_text()
    assert "Risk tiers" in md and "volume_only" in md
    rows = list(csv.DictReader((tmp_path / "audit-findings.csv").open()))
    assert rows and {"tier", "check", "record_id"} <= set(rows[0])
    assert {r["tier"] for r in rows} >= {"high", "medium", "low"}


def test_report_does_not_copy_record_text(tmp_path, copy_a, sample_config):
    main(["audit", str(copy_a), "--config", str(sample_config), "--out", str(tmp_path)])
    blob = (tmp_path / "audit-report.md").read_text() + (tmp_path / "audit-findings.csv").read_text()
    assert "lamp oil" not in blob and "tide gate" not in blob


def test_fail_on_exit_code(tmp_path, copy_a, sample_config):
    assert main(["audit", str(copy_a), "--config", str(sample_config), "--out", str(tmp_path), "--fail-on", "high"]) == 1


def test_compare_command(tmp_path, copy_a, copy_b, sample_config):
    main(["compare", str(copy_a), str(copy_b), "--config", str(sample_config), "--out", str(tmp_path), "--stem", "cmp"])
    assert "hash_mismatch" in (tmp_path / "cmp-report.md").read_text()


def test_leak_command(tmp_path):
    train = tmp_path / "train.jsonl"
    test = tmp_path / "test.jsonl"
    train.write_text("# EXAMPLE DATA synthetic\n" + json.dumps({"id": "t1", "text": "the quick synthetic fox jumps over a made up fence"}) + "\n")
    test.write_text(json.dumps({"id": "x1", "text": "The quick synthetic fox jumps over a made-up fence!"}) + "\n")
    main(["leak", str(train), str(test), "--out", str(tmp_path / "o")])
    assert "leak_exact" in (tmp_path / "o" / "audit-report.md").read_text()


def test_json_wrapper_input(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"_note": "EXAMPLE DATA synthetic", "records": [{"id": "a", "volume": "V", "text": "some invented line of text"}]}))
    main(["audit", str(p), "--out", str(tmp_path / "o")])
    assert "volume_only" in (tmp_path / "o" / "audit-report.md").read_text()
