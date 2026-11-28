"""All data in these tests is SYNTHETIC example data."""

from corpus_provenance_audit import load_config, load_records, run_audit, run_compare
from corpus_provenance_audit.checks import number_format, id_shape, normalize_id
from corpus_provenance_audit.config import AuditConfig, config_from_dict
import pytest


def checks(res_or_list, check):
    fl = res_or_list.findings if hasattr(res_or_list, "findings") else res_or_list
    return [f for f in fl if f.check == check]


def test_loads_csv_with_comment_line(copy_a):
    recs = load_records(copy_a)
    assert len(recs) == 27
    assert recs[0]["id"] == "EX-001"


def test_volume_only_and_no_provenance(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config))
    assert {f.record_id for f in checks(res, "volume_only")} == {"EX-014", "EX-015", "EX-016", "EX-017"}
    assert {f.record_id for f in checks(res, "no_provenance")} == {"EX-018", "EX-019"}
    assert all(f.tier == "high" for f in checks(res, "volume_only"))


def test_missing_single_field_is_low(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config))
    f = checks(res, "missing_fields")
    assert [x.record_id for x in f] == ["EX-013"]
    assert f[0].tier == "low"


def test_coverage_and_verified_share(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config))
    assert res.coverage["hash"] < 1.0
    assert res.summary["verified"] == 2
    assert checks(res, "low_verification")


def test_train_test_leak_exact_and_near(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config))
    assert len(checks(res, "leak_exact")) == 1
    assert checks(res, "leak_exact")[0].tier == "high"
    assert len(checks(res, "leak_near")) == 1


def test_duplicate_inside_one_split_is_medium(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config))
    d = checks(res, "duplicate_exact")
    assert len(d) == 1 and d[0].tier == "medium"


def test_digit_forms_and_number_formats_and_units(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config))
    assert {f.record_id for f in checks(res, "digit_form_outlier")} == {"EX-024"}
    assert {f.record_id for f in checks(res, "number_format_mix")} == {"EX-018", "EX-019"}
    assert [f.record_id for f in checks(res, "mixed_units")] == ["EX-025"]
    assert checks(res, "unit_spelling_variants")


def test_id_checks(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config))
    assert checks(res, "id_form_collision")
    assert "ex25b" in {f.record_id for f in checks(res, "id_shape_outlier")}


def test_duplicate_id_with_different_content_is_high():
    recs = [{"id": "A1", "volume": "V", "page": "1", "label": "L", "hash": "h", "text": "first invented sentence about a pier"},
            {"id": "A1", "volume": "V", "page": "2", "label": "M", "hash": "i", "text": "second invented line about a market"}]
    f = checks(run_audit(recs, AuditConfig()), "duplicate_id")
    assert f and f[0].tier == "high"


def test_expect_count(copy_a, sample_config):
    res = run_audit(load_records(copy_a), load_config(sample_config), expect_count=30)
    assert checks(res, "record_count_mismatch")[0].tier == "high"


def test_compare_copies(copy_a, copy_b, sample_config):
    cfg = load_config(sample_config)
    f = run_compare(load_records(copy_a), load_records(copy_b), cfg, "A", "B")
    assert checks(f, "record_count_mismatch")
    assert {x.record_id for x in checks(f, "only_in_one_copy")} == {"EX-019", "EX-022"}
    assert [x.record_id for x in checks(f, "hash_mismatch")] == ["EX-003"]
    assert [x.record_id for x in checks(f, "page_mismatch")] == ["EX-005"]
    assert [x.record_id for x in checks(f, "id_form_mismatch")] == ["EX-007"]
    assert checks(f, "group_count_mismatch")


def test_clean_corpus_has_no_high_findings():
    words = ["amber harbor lanterns", "copper kettles rattle", "silent orchard gates", "river pebbles gleam", "tall masts creak softly", "mossy stairs descend", "bakers carry warm loaves"]
    recs = [{"id": f"E{i}", "volume": "V1", "page": str(i), "label": f"L{i}", "hash": f"h{i}", "text": w} for i, w in enumerate(words, 1)]
    res = run_audit(recs, AuditConfig())
    assert res.top_tier() == "none"


def test_critical_use_raises_medium_to_high():
    recs = [{"id": "E1", "volume": "V1", "page": "1", "label": "", "hash": "", "text": "alpha beta gamma delta"},
            {"id": "E2", "volume": "V1", "page": "2", "label": "L2", "hash": "h2", "text": "other words entirely here"}]
    plain = run_audit(recs, AuditConfig())
    crit = run_audit(recs, config_from_dict({"context": {"critical_use": True}}))
    assert plain.findings[0].tier == "medium"
    assert crit.findings[0].tier == "high"
    assert crit.scan_priority == 0


def test_null_like_values_count_as_missing():
    recs = [{"id": "E1", "volume": "V1", "page": "N/A", "label": "unknown", "hash": "?", "text": "x"}]
    res = run_audit(recs, AuditConfig())
    assert checks(res, "volume_only")


def test_helpers():
    assert number_format("1,250") == "comma_grouped"
    assert number_format("12,5") == "decimal_comma"
    assert number_format("12.5") == "decimal_point"
    assert id_shape("EX-001") == "A-9"
    assert normalize_id("EX 001") == normalize_id("ex-001")


def test_misplaced_config_key_is_rejected():
    with pytest.raises(ValueError):
        config_from_dict({"fields": {"required": ["page"]}})


def test_nested_json_field_mapping():
    recs = [{"rid": "A", "src": {"vol": "V", "pg": "3"}, "t": "hello world again"}]
    cfg = config_from_dict({"fields": {"id": "rid", "volume": "src.vol", "page": "src.pg", "text": "t"}, "required": ["page"]})
    assert run_audit(recs, cfg).top_tier() == "none"
