"""Screening mode tests. No network. The 'API' is a fake."""

import json
from pathlib import Path

import pytest

from corpus_provenance_audit import screen as scr

FAKE_KEY = "sk-or-TEST-NOT-A-REAL-KEY-123456"


def settings(tmp_path, **kw):
    base = dict(cache_dir=tmp_path / "cache", log_dir=tmp_path / "logs")
    base.update(kw)
    return scr.ScreenSettings(**base)


def make_texts(tmp_path, n=3, size=300):
    d = tmp_path / "papers"
    d.mkdir()
    for i in range(n):
        (d / f"paper{i}.txt").write_text(f"synthetic example paper {i} text " * size)
    return d


def fake_post_factory(calls, usd=0.01):
    def post(body, key):
        calls.append(body)
        return {"choices": [{"message": {"content": json.dumps({"flags": []})}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "cost": usd}}
    return post


def test_dry_run_sends_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv(scr.KEY_ENV, FAKE_KEY)
    d = make_texts(tmp_path)
    called = []
    out = scr.screen([d], settings(tmp_path), post=lambda b, k: called.append(1), say=lambda m: None)
    assert called == []
    assert out["summary"]["mode"] == "dry-run" and out["summary"]["planned_usd"] > 0
    assert not (tmp_path / "cache").exists()


def test_live_needs_confirm_public(tmp_path, monkeypatch):
    monkeypatch.setenv(scr.KEY_ENV, FAKE_KEY)
    d = make_texts(tmp_path)
    with pytest.raises(SystemExit):
        scr.screen([d], settings(tmp_path, run=True), post=fake_post_factory([]), say=lambda m: None)


def test_live_needs_key(tmp_path, monkeypatch):
    monkeypatch.delenv(scr.KEY_ENV, raising=False)
    d = make_texts(tmp_path)
    with pytest.raises(SystemExit):
        scr.screen([d], settings(tmp_path, run=True, confirm_public=True), post=fake_post_factory([]), say=lambda m: None)


def test_spend_cap_stops_calls(tmp_path, monkeypatch):
    monkeypatch.setenv(scr.KEY_ENV, FAKE_KEY)
    d = make_texts(tmp_path, n=5)
    calls = []
    s = settings(tmp_path, run=True, confirm_public=True, max_usd=0.025)
    out = scr.screen([d], s, post=fake_post_factory(calls, usd=0.01), say=lambda m: None)
    assert len(calls) == 2
    assert out["summary"]["spent_usd"] <= 0.025
    assert out["summary"]["stopped_at_cap"] is True


def test_default_cap_is_fifteen():
    assert scr.ScreenSettings().max_usd == 15.0


def test_key_never_in_output_cache_or_log(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(scr.KEY_ENV, FAKE_KEY)
    d = make_texts(tmp_path)
    lines = []
    scr.screen([d], settings(tmp_path, run=True, confirm_public=True), post=fake_post_factory([]), say=lines.append)
    blob = "\n".join(lines)
    for p in (tmp_path / "cache").iterdir():
        blob += p.read_text()
    blob += (tmp_path / "logs" / "meter.jsonl").read_text()
    assert FAKE_KEY not in blob


def test_error_message_redacts_key(tmp_path, monkeypatch):
    monkeypatch.setenv(scr.KEY_ENV, FAKE_KEY)
    d = make_texts(tmp_path, n=1)
    lines = []

    def boom(body, key):
        raise OSError(f"failed with header Bearer {key}")

    scr.screen([d], settings(tmp_path, run=True, confirm_public=True), post=boom, say=lines.append)
    assert FAKE_KEY not in "\n".join(lines)


def test_meter_log_has_no_prompt_text(tmp_path, monkeypatch):
    monkeypatch.setenv(scr.KEY_ENV, FAKE_KEY)
    d = make_texts(tmp_path, n=1)
    scr.screen([d], settings(tmp_path, run=True, confirm_public=True), post=fake_post_factory([]), say=lambda m: None)
    log = (tmp_path / "logs" / "meter.jsonl").read_text()
    assert "synthetic example paper" not in log
    assert set(json.loads(log.splitlines()[0])) == {"file", "model", "prompt_tokens", "completion_tokens", "usd"}


def test_cache_prevents_second_charge(tmp_path, monkeypatch):
    monkeypatch.setenv(scr.KEY_ENV, FAKE_KEY)
    d = make_texts(tmp_path, n=1)
    calls = []
    s = settings(tmp_path, run=True, confirm_public=True)
    scr.screen([d], s, post=fake_post_factory(calls), say=lambda m: None)
    scr.screen([d], s, post=fake_post_factory(calls), say=lambda m: None)
    assert len(calls) == 1


def test_request_opts_out_of_logging_and_training(tmp_path):
    body = scr.build_body(settings(tmp_path), "text")
    assert body["provider"]["data_collection"] == "deny"
    assert body["temperature"] == 0


def test_private_looking_paths_refused(tmp_path):
    d = tmp_path / "private-notes"
    d.mkdir()
    (d / "a.txt").write_text("hello")
    lines = []
    out = scr.screen([d], settings(tmp_path), say=lines.append)
    assert out["summary"]["files"] == 0 and out["summary"]["refused"] == 1


def test_priority_terms_sorted_first(tmp_path):
    d = tmp_path / "papers"
    d.mkdir()
    (d / "a_general.txt").write_text("a synthetic paper about harbors")
    (d / "z_clinical.txt").write_text("a synthetic paper about clinical notes")
    s = settings(tmp_path, priority_terms=("clinical",))
    order = []
    scr.screen([d], s, say=order.append)
    assert "z_clinical.txt" in order[0]


def test_clinical_dataset_names_and_audio_refused(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    (d / "mimic_notes_dump.txt").write_text("synthetic")
    (d / "clip.wav").write_text("synthetic")
    (d / "ok_paper.txt").write_text("synthetic public paper")
    out = scr.screen([d], settings(tmp_path), say=lambda m: None)
    assert out["summary"]["files"] == 1 and out["summary"]["refused"] == 1


def test_allow_name_marker_lets_a_public_paper_through(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    (d / "mimic_paper_review.txt").write_text("synthetic public paper")
    out = scr.screen([d], settings(tmp_path, allow_name_markers=("mimic",)), say=lambda m: None)
    assert out["summary"]["files"] == 1


def test_private_markers_cannot_be_allowed(tmp_path):
    assert not scr.path_is_allowed(Path("x/private/a.txt"), ("private", "mimic"))


def test_tier_folders_run_in_order_with_sub_cap(tmp_path):
    root = tmp_path / "inbox"
    for t in ("tier1", "tier0"):
        (root / t).mkdir(parents=True)
    for i in range(3):
        (root / "tier0" / f"a{i}.txt").write_text(f"synthetic tier zero paper {i} " * 300)
    (root / "tier1" / "b.txt").write_text("synthetic tier one paper " * 300)
    lines = []
    s = settings(tmp_path, tier_caps={0: 0.0015})  # room for one tier-0 paper
    out = scr.screen([root], s, say=lines.append)
    sent = [l for l in lines if l.startswith("DRY RUN")]
    skipped = [l for l in lines if l.startswith("SKIP")]
    assert "a0.txt" in sent[0] and "b.txt" in sent[-1]
    assert len(skipped) == 2 and len(sent) == 2
