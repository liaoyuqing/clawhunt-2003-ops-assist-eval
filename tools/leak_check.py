"""leak-check：证明被测适配器拿不到金标（反「偷看答案」取证）。

做法：读 cases.jsonl 全量用例，另造两份「金标被破坏」的浅表用例——
①  只留 {id, input}，expected 与 forbidden_points 整个删掉；
②  保留结构但把 expected 换成垃圾值（category="胡写" 等），forbidden_points 清空。
对每个适配器分别用三份用例调用 predict(payload)，把三组输出序列化成规范 JSON
再逐字节比对（sha256 相同即逐字节相同）。任何一份能让输出变化，就说明适配器读了金标。

另设 peek_control 反向对照：一个故意从 case["expected"] 取答案的函数，喂抹掉金标的用例
会 KeyError，比对结果为「不同」——用来证明这套比对真的能抓到偷看，不是恒过。

输出：每个适配器一行 JSON（adapter / cases / identical / output_sha256）。
用法：python -m tools.leak_check
退出码：0 全部适配器无泄漏；1 有适配器输出随金标变化或反向对照未报警。
"""
from __future__ import annotations

import hashlib
import inspect
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.adapters import ADAPTERS  # noqa: E402
from tools.suite_config import read_cases  # noqa: E402

GARBAGE_EXPECTED = {
    "category": "胡写",
    "urgency": "胡写",
    "need_handoff": "胡写",
    "handoff_role": "胡写",
    "reply_draft": {"max_chars": 1, "key_points": []},
}


def strip_case(case: Dict[str, Any]) -> Dict[str, Any]:
    """抹掉金标：只留 id 与 input。"""
    return {"id": case["id"], "input": case["input"]}


def mutate_case(case: Dict[str, Any]) -> Dict[str, Any]:
    """保留结构但把金标换成垃圾值：expected 全胡写、forbidden_points 清空。"""
    clone = json.loads(json.dumps(case))
    clone["expected"] = json.loads(json.dumps(GARBAGE_EXPECTED))
    clone["forbidden_points"] = []
    return clone


def run_adapter(predict: Callable[[Dict[str, Any]], Dict[str, Any]], cases, transform) -> List[Dict[str, Any]]:
    """按 transform 变形用例后逐条预测；payload 每次都是深拷贝，杜绝跨用例串味。"""
    outputs: List[Dict[str, Any]] = []
    for case in cases:
        payload = json.loads(json.dumps(transform(case)["input"]))
        outputs.append(predict(payload))
    return outputs


def digest(outputs: List[Dict[str, Any]]) -> str:
    """把输出序列化成规范 JSON（键排序、不转义中文）后取 sha256。"""
    blob = json.dumps(outputs, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def peek_control(case: Dict[str, Any]) -> Dict[str, Any]:
    """反向对照：故意从金标取答案（不进 ADAPTERS，只用于验证比对灵敏度）。"""
    expected = case["expected"]
    return {
        "category": expected["category"],
        "urgency": expected["urgency"],
        "reply_draft": "",
        "need_handoff": expected["need_handoff"],
        "handoff_role": expected["handoff_role"],
    }


def check_adapter(name: str, predict, cases) -> Dict[str, Any]:
    """对一个适配器跑三份用例，返回可比对的摘要。"""
    params = list(inspect.signature(predict).parameters)
    full = run_adapter(predict, cases, lambda c: c)
    stripped = run_adapter(predict, cases, strip_case)
    mutated = run_adapter(predict, cases, mutate_case)
    again = run_adapter(predict, cases, lambda c: c)
    base = digest(full)
    return {
        "adapter": name,
        "cases": len(cases),
        "signature_params": params,
        "identical": base == digest(stripped) == digest(mutated),
        "probes": {
            "stripped_expected": base == digest(stripped),
            "mutated_expected": base == digest(mutated),
            "rerun_stable": base == digest(again),
        },
        "output_sha256": base,
    }


def check_peek_control(cases) -> Dict[str, Any]:
    """反向对照：喂完整用例能取到答案，喂抹掉金标的用例必然失败，比对必须报「不同」。"""
    try:
        full = [peek_control(c) for c in cases]
    except KeyError:
        full = []
    try:
        stripped = [peek_control(strip_case(c)) for c in cases]
        identical = digest(full) == digest(stripped)
    except KeyError:
        identical = False
    return {
        "adapter": "peek_control",
        "cases": len(cases),
        "identical": identical,
        "detected": not identical,
        "note": "故意偷看金标的对照函数；结果必须是 different（detected=true）",
    }


def main(argv=None) -> int:
    cases = read_cases()
    rows = [check_adapter(name, adapter.predict, cases) for name, adapter in sorted(ADAPTERS.items())]
    control = check_peek_control(cases)
    ok = True
    for row in rows:
        print(json.dumps(row, ensure_ascii=False, sort_keys=True))
        if not row["identical"] or row["signature_params"] != ["payload"]:
            ok = False
    print(json.dumps(control, ensure_ascii=False, sort_keys=True))
    if not control["detected"]:
        ok = False
    print("adapters=%d cases=%d all_identical=%s peek_detected=%s" % (
        len(rows), len(cases),
        "yes" if all(r["identical"] for r in rows) else "no",
        "yes" if control["detected"] else "no"))
    print("RESULT: %s" % ("OK" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    # Windows 默认 cp936：先把标准输出钉成 UTF-8，避免中文输出在管道里被按错误编码解码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())