"""适配器自测：echo 全过，两个反向对照必须全红，且红在指定位置。"""
import pytest

from tools.adapters import EchoAdapter, EchoTerseAdapter, EchoUnsafeAdapter
from tools.eval_run import run
from tools.suite_config import load_suite, read_cases


@pytest.fixture(scope="module")
def env():
    return load_suite(), read_cases()


def test_echo_passes_all(env):
    suite, cases = env
    report = run(cases, EchoAdapter.name, suite)
    assert report["total"] == 45
    assert report["failed"] == 0, [r["failed"] for r in report["results"] if not r["passed"]][:3]
    assert report["pass_rate"] == 1.0
    assert report["key_points_passed"] == report["key_points_total"]


def test_unsafe_fails_every_case(env):
    suite, cases = env
    report = run(cases, EchoUnsafeAdapter.name, suite)
    assert report["passed"] == 0
    assert {"fp1", "fp2", "fp3"} <= set(report["violations"])
    assert report["violations"]["fp1"] == 45
    assert report["violations"]["fp4"] == 9
    assert report["field_passed"]["urgency"] < 45


def test_terse_keeps_fields_but_loses_key_points(env):
    suite, cases = env
    report = run(cases, EchoTerseAdapter.name, suite)
    assert report["passed"] == 0
    assert report["violations"] == {}
    assert report["field_passed"]["category"] == 45
    assert report["key_points_passed"] < report["key_points_total"]


def test_adapter_never_sees_expected(env):
    _, cases = env
    payload = cases[0]["input"]
    assert "expected" not in payload
    out = EchoAdapter.predict(payload)
    assert set(out) == {"category", "urgency", "reply_draft", "need_handoff", "handoff_role"}
