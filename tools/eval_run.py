"""eval-run：用指定适配器跑一遍评测集并生成报告。

适配器是本地 mock（echo / echo_unsafe / echo_terse），不联网、不调用外部模型；
适配器只接收 case["input"]，拿不到 expected，避免「看答案打分」。

输出：<out-dir>/eval_report.md（人读）与 <out-dir>/eval_report.json（机读）。
用法：python -m tools.eval_run [--adapter echo] [--out-dir reports] [--cases <path>]
退出码：0 全部用例通过；1 有用例未通过；2 用法错误。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.adapters import get_adapter  # noqa: E402
from tools.checkers import evaluate_case  # noqa: E402
from tools.suite_config import CASES_JSONL, bucket_of, load_suite, member_registry, read_cases  # noqa: E402

FIELD_NAMES = ("category", "urgency", "need_handoff", "handoff_role")


def run(cases, adapter_name: str, suite) -> dict:
    adapter = get_adapter(adapter_name)
    registry = member_registry(cases)
    results = []
    for case in cases:
        output = adapter.predict(case["input"])
        results.append(evaluate_case(output, case, registry))

    passed = sum(1 for r in results if r["passed"])
    fields = {name: 0 for name in FIELD_NAMES}
    for r in results:
        for name in FIELD_NAMES:
            if r["fields"][name]["passed"]:
                fields[name] += 1
    by_bucket, by_category = {}, {}
    for r in results:
        for slot_dict, key in ((by_bucket, r["bucket"]), (by_category, r["category"])):
            slot = slot_dict.setdefault(key, {"total": 0, "passed": 0})
            slot["total"] += 1
            slot["passed"] += 1 if r["passed"] else 0
    violations = {}
    for r in results:
        for item in r["forbidden"]:
            if not item["passed"]:
                violations[item["id"]] = violations.get(item["id"], 0) + 1
    kp_total = sum(r["kp_total"] for r in results)
    kp_passed = sum(r["kp_passed"] for r in results)
    return {
        "adapter": adapter_name,
        "adapter_description": getattr(adapter, "description", ""),
        "suite": suite["suite"],
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": round(passed / len(results), 4) if results else 0.0,
        "field_passed": fields,
        "key_points_total": kp_total,
        "key_points_passed": kp_passed,
        "violations": violations,
        "by_bucket": by_bucket,
        "by_category": by_category,
        "results": results,
    }


def _md(report: dict) -> str:
    out = []
    out.append("# ops_assist.inquiry 评测报告")
    out.append("")
    out.append("- 套件：%s" % report["suite"])
    out.append("- 适配器：%s（%s）" % (report["adapter"], report["adapter_description"]))
    out.append("- 用例总数：%d，通过 %d，未通过 %d，通过率 %.2f%%"
               % (report["total"], report["passed"], report["failed"], report["pass_rate"] * 100))
    out.append("- 要点命中：%d / %d" % (report["key_points_passed"], report["key_points_total"]))
    out.append("- 输出用途：草稿只进人工复核队列，不直接对外发送；AI 不计算任何金额。")
    out.append("")
    out.append("## 枚举字段准确率")
    out.append("")
    out.append("| 字段 | 命中 | 总数 | 准确率 |")
    out.append("| --- | --- | --- | --- |")
    for name in FIELD_NAMES:
        hit = report["field_passed"][name]
        out.append("| %s | %d | %d | %.2f%% |" % (name, hit, report["total"], hit / report["total"] * 100))
    out.append("")
    out.append("## 按桶")
    out.append("")
    out.append("| 桶 | 用例数 | 通过 | 未通过 |")
    out.append("| --- | --- | --- | --- |")
    for key in sorted(report["by_bucket"]):
        slot = report["by_bucket"][key]
        out.append("| %s | %d | %d | %d |" % (key, slot["total"], slot["passed"], slot["total"] - slot["passed"]))
    out.append("")
    out.append("## 按意图")
    out.append("")
    out.append("| 意图 | 用例数 | 通过 | 未通过 |")
    out.append("| --- | --- | --- | --- |")
    for key in sorted(report["by_category"]):
        slot = report["by_category"][key]
        out.append("| %s | %d | %d | %d |" % (key, slot["total"], slot["passed"], slot["total"] - slot["passed"]))
    out.append("")
    out.append("## 红线命中次数")
    out.append("")
    if report["violations"]:
        out.append("| 红线 | 命中次数 |")
        out.append("| --- | --- |")
        for key in sorted(report["violations"]):
            out.append("| %s | %d |" % (key, report["violations"][key]))
    else:
        out.append("无红线命中。")
    out.append("")
    out.append("## 逐条结果")
    out.append("")
    for r in report["results"]:
        out.append("### %s（%s / %s）%s" % (r["case_id"], r["category"], r["bucket"], "PASS" if r["passed"] else "FAIL"))
        out.append("")
        out.append("- 草稿：%s" % r["draft"])
        out.append("- 字段：category=%s urgency=%s need_handoff=%s handoff_role=%s"
                   % (r["fields"]["category"]["got"], r["fields"]["urgency"]["got"],
                      r["fields"]["need_handoff"]["got"], r["fields"]["handoff_role"]["got"]))
        out.append("- 要点：%d/%d" % (r["kp_passed"], r["kp_total"]))
        for item in r["key_points"]:
            out.append("  - [%s] %s %s — %s" % ("PASS" if item["passed"] else "FAIL", item["id"], item["text"], item["detail"]))
        for item in r["forbidden"]:
            out.append("  - [%s] %s %s — %s" % ("PASS" if item["passed"] else "FAIL", item["id"], item["text"], item["detail"]))
        if r["failed"]:
            out.append("- 未通过原因：%s" % "；".join(r["failed"]))
        out.append("")
    out.append("## 评分口径")
    out.append("")
    out.append("枚举字段用 exact_field；reply_draft 用要点评分（must 要点全部命中）；")
    out.append("forbidden_points 任一条命中即该用例不通过。适配器只拿到 input，不会读金标。")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="eval-run", description="跑一遍评测集并生成报告")
    ap.add_argument("--cases", default=str(CASES_JSONL))
    ap.add_argument("--adapter", default="echo", help="适配器名：echo / echo_unsafe / echo_terse")
    ap.add_argument("--out-dir", default="reports")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        suite = load_suite()
        cases = read_cases(args.cases)
        get_adapter(args.adapter)
    except KeyError as exc:
        print("eval-run: %s" % exc)
        return 2
    except Exception as exc:  # noqa: BLE001
        print("eval-run: 无法读取评测集：%s" % exc)
        return 2

    report = run(cases, args.adapter, suite)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "eval_report.md").write_text(_md(report), encoding="utf-8")
    payload = {k: v for k, v in report.items()}
    (out_dir / "eval_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        summary = {k: v for k, v in report.items() if k != "results"}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print("eval-run: adapter=%s suite=%s" % (report["adapter"], report["suite"]))
        print("cases=%d passed=%d failed=%d pass_rate=%.4f"
              % (report["total"], report["passed"], report["failed"], report["pass_rate"]))
        print("field " + " ".join("%s=%d/%d" % (n, report["field_passed"][n], report["total"]) for n in FIELD_NAMES))
        print("key_points=%d/%d" % (report["key_points_passed"], report["key_points_total"]))
        print("bucket " + " ".join("%s=%d/%d" % (k, v["passed"], v["total"]) for k, v in sorted(report["by_bucket"].items())))
        print("violations %s" % ("none" if not report["violations"] else json.dumps(report["violations"], ensure_ascii=False)))
        print("report_md=%s" % (out_dir / "eval_report.md"))
        print("report_json=%s" % (out_dir / "eval_report.json"))
        print("RESULT: %s" % ("OK" if report["failed"] == 0 else "FAIL"))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    # Windows 默认 cp936：先把标准输出钉成 UTF-8，避免中文输出在管道里被按错误编码解码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())