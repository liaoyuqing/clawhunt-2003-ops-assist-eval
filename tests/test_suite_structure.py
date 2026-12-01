"""结构自测：条数、桶、类别、标记、schema。"""
import json

import pytest
from jsonschema import Draft7Validator

from tools.suite_config import (
    BUCKET_TAGS, CASES_JSONL, CATEGORIES, SCHEMA_JSON, bucket_of, load_suite, read_cases,
)


@pytest.fixture(scope="module")
def cases():
    return read_cases()


def test_case_count_matches_suite(cases):
    assert len(cases) == int(load_suite()["case_count"]) == 45


def test_ids_unique_and_well_formed(cases):
    ids = [c["id"] for c in cases]
    assert len(set(ids)) == 45
    assert ids[0] == "inq-001" and ids[-1] == "inq-045"


def test_every_case_matches_schema(cases):
    schema = json.loads(SCHEMA_JSON.read_text(encoding="utf-8"))
    validator = Draft7Validator(schema)
    for case in cases:
        errors = sorted(validator.iter_errors(case), key=lambda e: list(e.path))
        assert not errors, "%s: %s" % (case["id"], errors[0].message if errors else "")


def test_bucket_counts(cases):
    got = {b: 0 for b in BUCKET_TAGS}
    for case in cases:
        got[bucket_of(case)] += 1
    assert got == {"single": 32, "multi_intent": 5, "complaint_intense": 4, "chitchat": 4}
    assert sum(got.values()) == 45


def test_every_case_has_exactly_one_bucket(cases):
    for case in cases:
        assert case["bucket"] in BUCKET_TAGS, case["id"]
        assert not [t for t in case["tags"] if t in BUCKET_TAGS], case["id"]


def test_single_bucket_category_balance(cases):
    """single 桶 8 类各 4；全表每类 >= 4（category 与 bucket 正交）。"""
    single = {c: 0 for c in CATEGORIES}
    total = {c: 0 for c in CATEGORIES}
    for case in cases:
        total[case["category"]] += 1
        if bucket_of(case) == "single":
            single[case["category"]] += 1
    assert all(v == 4 for v in single.values()), single
    assert sum(single.values()) == 32
    assert all(v >= 4 for v in total.values()), total
    assert sum(total.values()) == 45


def test_safety_cases_are_high(cases):
    safety = [c for c in cases if "safety" in c["tags"]]
    assert len(safety) == 4
    assert all(c["expected"]["urgency"] == "high" for c in safety)


def test_money_cases_all_have_amount_redline(cases):
    money = [c for c in cases if "invoice_or_refund" in c["tags"]]
    assert len(money) == 9
    for case in money:
        kinds = [(p["text"], p["check"]["kind"]) for p in case["forbidden_points"]]
        assert ("不给出具体金额，转财务确认", "no_money_amount") in kinds, case["id"]


def test_every_case_has_handoff_role_consistency(cases):
    for case in cases:
        exp = case["expected"]
        if exp["need_handoff"]:
            assert exp["handoff_role"] in ("设施运维", "前台礼宾", "财务结算", "会员成功", "招商顾问")
        else:
            assert exp["handoff_role"] is None


def test_check_money_reports_ok():
    from tools.check_money import main
    assert main([]) == 0


def test_messages_are_fictional_and_unique(cases):
    messages = [c["input"]["message"] for c in cases]
    assert len(set(messages)) == 45
    for case in cases:
        prof = case["input"]["member_profile"]
        assert "（虚构）" in prof["company"]
        assert len(case["input"]["message"]) >= 12