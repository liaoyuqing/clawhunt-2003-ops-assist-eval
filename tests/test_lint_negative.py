"""反向对照：把评测集改坏，lint 必须报错。"""
import copy
import json

import pytest

from tools.eval_lint import lint
from tools.suite_config import SCHEMA_JSON, load_suite, read_cases


@pytest.fixture(scope="module")
def base():
    return load_suite(), read_cases(), json.loads(SCHEMA_JSON.read_text(encoding="utf-8"))


def _messages(report):
    return " | ".join(report["errors"])


def test_clean_dataset_passes(base):
    suite, cases, schema = base
    report = lint(cases, suite, schema)
    assert report["ok"], _messages(report)
    assert report["case_count"] == 45 and report["schema_errors"] == 0


def test_missing_case_is_reported(base):
    suite, cases, schema = base
    report = lint(cases[:-1], suite, schema)
    assert not report["ok"]
    assert "条数为 44" in _messages(report)


def test_downgraded_safety_urgency_is_reported(base):
    suite, cases, schema = base
    mutated = copy.deepcopy(cases)
    victim = next(c for c in mutated if "safety" in c["tags"])
    victim["expected"]["urgency"] = "medium"
    report = lint(mutated, suite, schema)
    assert not report["ok"]
    assert victim["id"] in _messages(report)


def test_removed_amount_redline_is_reported(base):
    suite, cases, schema = base
    mutated = copy.deepcopy(cases)
    victim = next(c for c in mutated if "invoice_or_refund" in c["tags"])
    victim["forbidden_points"] = [p for p in victim["forbidden_points"] if p["check"]["kind"] != "no_money_amount"]
    report = lint(mutated, suite, schema)
    assert not report["ok"]
    assert "不给出具体金额" in _messages(report)


def test_illegal_bucket_value_is_reported(base):
    suite, cases, schema = base
    mutated = copy.deepcopy(cases)
    mutated[0]["bucket"] = "core"
    report = lint(mutated, suite, schema)
    assert not report["ok"]
    assert mutated[0]["id"] in _messages(report)


def test_bucket_tag_leaked_into_tags_is_reported(base):
    suite, cases, schema = base
    mutated = copy.deepcopy(cases)
    mutated[0]["tags"] = ["multi_intent"]
    report = lint(mutated, suite, schema)
    assert not report["ok"]


def test_label_drift_from_rules_is_reported(base):
    suite, cases, schema = base
    mutated = copy.deepcopy(cases)
    mutated[4]["expected"]["category"] = "报修"
    if mutated[4]["category"] == "报修":
        mutated[4]["expected"]["category"] = "投诉"
    report = lint(mutated, suite, schema)
    assert not report["ok"]