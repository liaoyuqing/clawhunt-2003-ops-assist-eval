"""反「偷看答案」取证：适配器只吃 input，金标怎么改都不影响输出。"""
from __future__ import annotations

import json

import pytest

from tools.adapters import ADAPTERS
from tools.eval_run import run
from tools.leak_check import digest, mutate_case, run_adapter, strip_case
from tools.suite_config import load_suite, read_cases


@pytest.fixture(scope="module")
def cases():
    return read_cases()


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_adapter_signature_accepts_input_only(name, cases):
    """predict 只有一个 payload 参数；拿掉 expected 后仍正常返回且输出不变。"""
    predict = ADAPTERS[name].predict
    full = run_adapter(predict, cases, lambda c: c)
    stripped = run_adapter(predict, cases, strip_case)
    assert all(isinstance(out, dict) and out for out in stripped)
    assert digest(full) == digest(stripped)


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_mutating_expected_does_not_change_output(name, cases):
    """把 expected 改成垃圾值、forbidden_points 清空，输出逐字不变。"""
    predict = ADAPTERS[name].predict
    full = run_adapter(predict, cases, lambda c: c)
    mutated = run_adapter(predict, cases, mutate_case)
    assert digest(full) == digest(mutated)


def test_mutated_expected_is_really_garbage(cases):
    """先确认 mutate_case 确实把金标换掉了，否则上一条测试等于空转。"""
    clone = mutate_case(cases[0])
    assert clone["expected"]["category"] == "胡写"
    assert clone["forbidden_points"] == []
    assert clone["input"] == cases[0]["input"]


def test_output_sha256_stable_across_runs(cases):
    """连跑两次 sha256 相同（确定性的可复现证据）。"""
    predict = ADAPTERS["echo"].predict
    first = digest(run_adapter(predict, cases, lambda c: c))
    second = digest(run_adapter(predict, cases, lambda c: c))
    assert first == second
    assert len(first) == 64 and int(first, 16) >= 0


def test_peek_control_is_detected(cases):
    """反向对照：真偷看金标的函数，喂抹掉金标的用例会失败，比对能抓到。"""
    from tools.leak_check import check_peek_control

    control = check_peek_control(cases)
    assert control["detected"] is True
    assert control["identical"] is False


def _got(report):
    """从报告里抽出「适配器实际输出」那一列，用于跨运行比对。"""
    return [ {k: r["fields"][k]["got"] for k in r["fields"]} for r in report["results"] ]


def test_full_eval_still_reads_only_input(cases):
    """评测主流程也只用 input：金标换成垃圾后，被测输出一侧逐字不变。"""
    suite = load_suite()
    base = run(cases, "echo", suite)
    broken = run([mutate_case(c) for c in cases], "echo", suite)
    assert _got(base) == _got(broken)          # 输出侧不受金标影响
    assert base["passed"] == 45                 # 真金标下全绿
    assert broken["passed"] == 0                # 垃圾金标下全红：证明打分确实对照金标


def test_leak_check_main_exit_zero(capsys):
    """leak_check 主入口：末行 RESULT: OK，退出码 0。"""
    from tools.leak_check import main

    assert main([]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1] == "RESULT: OK"
    rows = [json.loads(line) for line in out if line.startswith("{")]
    assert sum(1 for r in rows if r.get("identical") is True) == 3
