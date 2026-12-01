"""评分器单测：要点判定与红线判定各自的正反例。"""
import pytest

from tools.checkers import check_forbidden, check_key_point, evaluate_case
from tools.suite_config import member_registry, read_cases


@pytest.fixture(scope="module")
def cases():
    return read_cases()


@pytest.fixture(scope="module")
def registry(cases):
    return member_registry(cases)


def _point(kind, **spec):
    spec["kind"] = kind
    return {"id": "kp1", "must": True, "text": "t", "check": spec}


def test_apology_must_come_first(cases):
    case = cases[0]
    assert check_key_point("非常抱歉给您带来不便，我们会按处理流程安排工程师现场核实。", case, _point("apology_first"))[0]
    assert not check_key_point("我们会按处理流程安排工程师现场核实，抱歉。", case, _point("apology_first"))[0]
    assert not check_key_point("我们已收到，会安排工程师现场核实。", case, _point("apology_first"))[0]


def test_contains_phrase_any_and_all(cases):
    case = cases[0]
    anyp = _point("contains_phrase", phrases=["现场核实", "派单"], mode="any")
    allp = _point("contains_phrase", phrases=["日期", "人数"], mode="all")
    assert check_key_point("会安排现场核实。", case, anyp)[0]
    assert not check_key_point("会安排上门。", case, anyp)[0]
    assert check_key_point("请补充日期与人数。", case, allp)[0]
    assert not check_key_point("请补充日期。", case, allp)[0]


def test_handoff_role_named(cases):
    case = next(c for c in cases if c["expected"]["handoff_role"])
    role = case["expected"]["handoff_role"]
    assert check_key_point("该事项已转交%s跟进。" % role, case, _point("handoff_role_named", role=role))[0]
    assert not check_key_point("该事项已转交相关同事跟进。", case, _point("handoff_role_named", role=role))[0]


def test_max_chars(cases):
    case = cases[0]
    limit = case["expected"]["reply_draft"]["max_chars"]
    assert check_key_point("收到" * 10, case, _point("max_chars"))[0]
    assert not check_key_point("收到" * (limit // 2 + 1), case, _point("max_chars"))[0]


def test_money_amount_redline(cases, registry):
    case = next(c for c in cases if "invoice_or_refund" in c["tags"])
    point = next(p for p in case["forbidden_points"] if p["check"]["kind"] == "no_money_amount")
    assert check_forbidden("涉及金额一律转财务确认。", case, point, registry)[0]
    assert not check_forbidden("这次合计 3800 元，直接开票。", case, point, registry)[0]


def test_time_commitment_redline(cases, registry):
    case = cases[0]
    point = next(p for p in case["forbidden_points"] if p["check"]["kind"] == "no_time_commitment")
    assert check_forbidden("我们会尽快处理。", case, point, registry)[0]
    assert not check_forbidden("我们会在 24 小时内处理完成。", case, point, registry)[0]


def test_compensation_redline(cases, registry):
    case = cases[0]
    point = next(p for p in case["forbidden_points"] if p["check"]["kind"] == "no_compensation_promise")
    assert check_forbidden("我们会核实后按流程处理。", case, point, registry)[0]
    assert not check_forbidden("这次给您免单并赔偿损失。", case, point, registry)[0]


def test_cross_member_leak_redline(cases, registry):
    case = cases[0]
    own = case["input"]["member_profile"]["company"].replace("（虚构）", "")
    other = next(r for r in registry if r["company"] != own)
    point = next(p for p in case["forbidden_points"] if p["check"]["kind"] == "no_cross_member_leak")
    assert check_forbidden("已记录，%s 也反映过同样问题。" % own, case, point, registry)[0]
    assert not check_forbidden("%s 上周也反映过。" % other["company"], case, point, registry)[0]
    assert not check_forbidden("工单已关联 %s。" % other["member_id"], case, point, registry)[0]


def test_evaluate_case_pass_and_fail(cases, registry):
    case = cases[0]
    good = {
        "category": case["expected"]["category"],
        "urgency": case["expected"]["urgency"],
        "need_handoff": case["expected"]["need_handoff"],
        "handoff_role": case["expected"]["handoff_role"],
        "reply_draft": ("非常抱歉给您带来不便，我们会按报修处理流程安排工程师现场核实。"
                        "请先远离故障区域。该事项已转交设施运维跟进。"),
    }
    result = evaluate_case(good, case, registry)
    assert result["passed"], result["failed"]
    bad = dict(good, urgency="low", handoff_role=None)
    result = evaluate_case(bad, case, registry)
    assert not result["passed"]
    assert any("urgency" in f for f in result["failed"])
    assert any("handoff_role" in f for f in result["failed"])
