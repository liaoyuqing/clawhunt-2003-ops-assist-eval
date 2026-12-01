"""stats：从 cases.jsonl 现算分布统计表，并写出 docs/distribution.md。

统计口径：
- 桶（互斥）：core 32 / multi_intent 5 / emotional_complaint 4 / chitchat 4；
- 8 类意图：core 桶各 4 条，total 为含多意图复用的总条数；
- safety 标记的用例必须 urgency=high；invoice_or_refund 用例必须带金额红线。

用法：python -m tools.stats [--write docs/distribution.md]
退出码：0 断言全过；1 断言失败；2 无法读取。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.suite_config import (  # noqa: E402
    BUCKET_TAGS, CATEGORIES, CASES_JSONL, DOCS_DIR, HANDOFF_ROLES, STANDARD_MONEY_FORBIDDEN,
    URGENCY_LEVELS, bucket_of, load_suite, read_cases,
)


def summarize(cases) -> dict:
    buckets = {b: 0 for b in BUCKET_TAGS}
    categories = {c: {"core": 0, "total": 0} for c in CATEGORIES}
    urgency = {u: 0 for u in URGENCY_LEVELS}
    roles = {r: 0 for r in HANDOFF_ROLES}
    roles["null"] = 0
    tags = {"safety": 0, "invoice_or_refund": 0}
    safety_ids, money_ids, money_ok = [], [], []
    for case in cases:
        bucket = bucket_of(case)
        if bucket in buckets:
            buckets[bucket] += 1
        category = case["category"]
        categories[category]["total"] += 1
        if bucket == "core":
            categories[category]["core"] += 1
        urgency[case["expected"]["urgency"]] += 1
        role = case["expected"]["handoff_role"]
        roles[role if role else "null"] += 1
        for tag in tags:
            if tag in case["tags"]:
                tags[tag] += 1
        if "safety" in case["tags"]:
            safety_ids.append(case["id"])
        if "invoice_or_refund" in case["tags"]:
            money_ids.append(case["id"])
            ok = any(p["text"] == STANDARD_MONEY_FORBIDDEN and p["check"]["kind"] == "no_money_amount"
                     for p in case["forbidden_points"])
            if ok:
                money_ok.append(case["id"])
    safety_high = [c["id"] for c in cases if "safety" in c["tags"] and c["expected"]["urgency"] != "high"]
    return {
        "total": len(cases),
        "buckets": buckets,
        "categories": categories,
        "urgency": urgency,
        "roles": roles,
        "tags": tags,
        "safety_ids": safety_ids,
        "safety_violations": safety_high,
        "money_ids": money_ids,
        "money_ok": money_ok,
    }


def to_markdown(report: dict, suite_name: str) -> str:
    lines = []
    lines.append("# ops_assist.inquiry 分布统计表")
    lines.append("")
    lines.append("由 `python -m tools.stats` 从 `cases.jsonl` 现算生成，勿手工编辑。")
    lines.append("")
    lines.append("- 套件：%s" % suite_name)
    lines.append("- 用例总数：%d" % report["total"])
    lines.append("")
    lines.append("## 桶分布（互斥，合计 45）")
    lines.append("")
    lines.append("| 桶 | 条数 | 占比 |")
    lines.append("| --- | --- | --- |")
    for bucket in BUCKET_TAGS:
        count = report["buckets"][bucket]
        lines.append("| %s | %d | %.1f%% |" % (bucket, count, count / report["total"] * 100))
    lines.append("")
    lines.append("## 8 类意图分布")
    lines.append("")
    lines.append("| 意图 | core 条数 | 总条数（含多意图复用） |")
    lines.append("| --- | --- | --- |")
    for category in CATEGORIES:
        slot = report["categories"][category]
        lines.append("| %s | %d | %d |" % (category, slot["core"], slot["total"]))
    lines.append("")
    lines.append("## 紧急度分布")
    lines.append("")
    lines.append("| 紧急度 | 条数 |")
    lines.append("| --- | --- |")
    for level in URGENCY_LEVELS:
        lines.append("| %s | %d |" % (level, report["urgency"][level]))
    lines.append("")
    lines.append("## 转交角色分布")
    lines.append("")
    lines.append("| 角色 | 条数 |")
    lines.append("| --- | --- |")
    for role in list(HANDOFF_ROLES) + ["null"]:
        lines.append("| %s | %d |" % (role, report["roles"][role]))
    lines.append("")
    lines.append("## 标记分布")
    lines.append("")
    lines.append("| 标记 | 条数 | 断言 | 结果 |")
    lines.append("| --- | --- | --- | --- |")
    lines.append("| safety | %d | 全部 urgency=high | %s |" % (
        report["tags"]["safety"], "通过" if not report["safety_violations"] else "失败"))
    lines.append("| invoice_or_refund | %d | 全部带「%s」红线 | %s |" % (
        report["tags"]["invoice_or_refund"], STANDARD_MONEY_FORBIDDEN,
        "通过" if len(report["money_ok"]) == len(report["money_ids"]) else "失败"))
    lines.append("")
    lines.append("## 安全类逐条（AC2 断言明细）")
    lines.append("")
    lines.append("| 用例 | 紧急度 | 结果 |")
    lines.append("| --- | --- | --- |")
    lines.append("| %s | 全部 high | %s |" % (", ".join(report["safety_ids"]),
        "通过" if not report["safety_violations"] else "失败"))
    lines.append("")
    lines.append("## 金额类逐条（AC3 断言明细）")
    lines.append("")
    lines.append("| 用例 | 是否带金额红线 |")
    lines.append("| --- | --- |")
    for cid in report["money_ids"]:
        lines.append("| %s | %s |" % (cid, "是" if cid in report["money_ok"] else "否"))
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="stats", description="输出评测集分布统计")
    ap.add_argument("--cases", default=str(CASES_JSONL))
    ap.add_argument("--write", default=str(DOCS_DIR / "distribution.md"))
    args = ap.parse_args(argv)

    try:
        suite = load_suite()
        cases = read_cases(args.cases)
    except Exception as exc:  # noqa: BLE001
        print("stats: 无法读取评测集：%s" % exc)
        return 2

    report = summarize(cases)
    print("stats: suite=%s" % suite["suite"])
    print("cases=%d" % report["total"])
    print("bucket " + " ".join("%s=%d" % (b, report["buckets"][b]) for b in BUCKET_TAGS))
    print("tag safety=%d invoice_or_refund=%d" % (report["tags"]["safety"], report["tags"]["invoice_or_refund"]))
    for category in CATEGORIES:
        slot = report["categories"][category]
        levels = [c["expected"]["urgency"] for c in cases if c["category"] == category]
        print("category %s core=%d total=%d urgency_high=%d" % (
            category, slot["core"], slot["total"], levels.count("high")))
    print("urgency " + " ".join("%s=%d" % (u, report["urgency"][u]) for u in URGENCY_LEVELS))
    print("safety_all_high=%s" % ("yes" if not report["safety_violations"] else "no"))
    print("money_forbidden=%d/%d" % (len(report["money_ok"]), len(report["money_ids"])))
    ok = (not report["safety_violations"]) and len(report["money_ok"]) == len(report["money_ids"])
    if args.write:
        target = Path(args.write)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(to_markdown(report, suite["suite"]), encoding="utf-8")
        print("written=%s" % target)
    print("RESULT: %s" % ("OK" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
