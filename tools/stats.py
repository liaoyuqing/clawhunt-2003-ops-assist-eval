"""stats：从 cases.jsonl 现算分布统计表，并写出 docs/distribution.md。

两个正交维度，各自独立输出与断言：
- bucket（互斥单值，每条恰好一个）：single 32 / multi_intent 5 / complaint_intense 4 / chitchat 4，和=45；
- category（8 类枚举，每条恰好一个）：全表每类 >= 4 条，其中 single 桶 8 类各恰 4 条（=32）；
- 断言：bucket 互斥且和=45、chitchat 恰 4、category 每类 >=4、single 桶 8 类各 4；
- safety 标记必须 urgency=high；invoice_or_refund 必须带金额红线。

用法：python -m tools.stats [--write docs/distribution.md]
退出码：0 断言全过；1 断言失败；2 无法读取。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.suite_config import (  # noqa: E402
    BUCKET_COUNTS, BUCKET_TAGS, CATEGORIES, CASES_JSONL, DOCS_DIR, HANDOFF_ROLES,
    STANDARD_MONEY_FORBIDDEN, URGENCY_LEVELS, bucket_of, load_suite, read_cases,
)


def summarize(cases) -> dict:
    buckets = {b: 0 for b in BUCKET_TAGS}
    categories = {c: {"single": 0, "total": 0} for c in CATEGORIES}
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
        if bucket == "single":
            categories[category]["single"] += 1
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


def violations(report: dict) -> list:
    """四个分布断言，返回失败清单（空 = 全过）。"""
    bad = []
    bucket_sum = sum(report["buckets"][b] for b in BUCKET_TAGS)
    if bucket_sum != report["total"]:
        bad.append("bucket 合计 %d != 用例总数 %d" % (bucket_sum, report["total"]))
    for bucket, want in BUCKET_COUNTS.items():
        got = report["buckets"][bucket]
        if got != want:
            bad.append("bucket %s=%d，要求 %d" % (bucket, got, want))
    single_sum = sum(report["categories"][c]["single"] for c in CATEGORIES)
    if single_sum != BUCKET_COUNTS["single"]:
        bad.append("single 桶按 category 合计 %d，要求 32" % single_sum)
    for category in CATEGORIES:
        slot = report["categories"][category]
        if slot["total"] < 4:
            bad.append("category %s 全表 %d 条，要求 >=4" % (category, slot["total"]))
        if slot["single"] != 4:
            bad.append("single 桶 category %s 有 %d 条，要求 4" % (category, slot["single"]))
    if report["safety_violations"]:
        bad.append("safety 用例未全部 high：%s" % "、".join(report["safety_violations"]))
    if len(report["money_ok"]) != len(report["money_ids"]):
        bad.append("金额用例缺红线：%d/%d" % (len(report["money_ok"]), len(report["money_ids"])))
    return bad


def to_markdown(report: dict, suite_name: str) -> str:
    lines = []
    lines.append("# ops_assist.inquiry 分布统计表")
    lines.append("")
    lines.append("由 `python -m tools.stats` 从 `cases.jsonl` 现算生成，勿手工编辑。")
    lines.append("")
    lines.append("- 套件：%s" % suite_name)
    lines.append("- 用例总数：%d" % report["total"])
    lines.append("")
    lines.append("## 桶分布（bucket 字段，互斥单值，合计 45）")
    lines.append("")
    lines.append("| 桶 | 条数 | 占比 |")
    lines.append("| --- | --- | --- |")
    for bucket in BUCKET_TAGS:
        count = report["buckets"][bucket]
        lines.append("| %s | %d | %.1f%% |" % (bucket, count, count / report["total"] * 100))
    lines.append("")
    lines.append("## 8 类意图分布")
    lines.append("")
    lines.append("| 意图 | 全表条数 | 其中 single 桶条数 |")
    lines.append("| --- | --- | --- |")
    for category in CATEGORIES:
        slot = report["categories"][category]
        lines.append("| %s | %d | %d |" % (category, slot["total"], slot["single"]))
    lines.append("")
    lines.append("## 两个正交维度的口径")
    lines.append("")
    lines.append("| 统计口径 | 结果 |")
    lines.append("| --- | --- |")
    lines.append("| bucket（互斥单值） | %s（合计 %d） |" % (" / ".join("%s %d" % (b, report["buckets"][b]) for b in BUCKET_TAGS), sum(report["buckets"][b] for b in BUCKET_TAGS)))
    lines.append("| 全表按 category | %s（合计 %d） |" % (" / ".join("%s %d" % (c, report["categories"][c]["total"]) for c in CATEGORIES), sum(report["categories"][c]["total"] for c in CATEGORIES)))
    lines.append("| single 桶内按 category | %s（合计 %d） |" % (" / ".join("%s %d" % (c, report["categories"][c]["single"]) for c in CATEGORIES), sum(report["categories"][c]["single"] for c in CATEGORIES)))
    lines.append("")
    lines.append("读法：bucket 与 category 正交——每条用例有且只有一个 bucket，也恰好一个 category。")
    lines.append("45 = 32 + 5 + 4 + 4 是 bucket 维度的分法；8 类全表条数相加同样是 45，因为多意图/激烈投诉/闲聊用例同样带一个 category。")
    lines.append("需求「8 类各 4 条」对应 single 桶（32 条）；全表每个 category 都 >= 4 条。")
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
    bad = violations(report)
    print("stats: suite=%s" % suite["suite"])
    print("cases=%d" % report["total"])
    print("bucket: {" + ", ".join("%s: %d" % (b, report["buckets"][b]) for b in BUCKET_TAGS) + "}")
    print("tag safety=%d invoice_or_refund=%d" % (report["tags"]["safety"], report["tags"]["invoice_or_refund"]))
    for category in CATEGORIES:
        slot = report["categories"][category]
        levels = [c["expected"]["urgency"] for c in cases if c["category"] == category]
        print("category %s total=%d single=%d urgency_high=%d" % (
            category, slot["total"], slot["single"], levels.count("high")))
    print("assert bucket_mutually_exclusive=%s sum=%d" % (
        "yes" if all(report["buckets"][b] == BUCKET_COUNTS[b] for b in BUCKET_TAGS) else "no",
        sum(report["buckets"][b] for b in BUCKET_TAGS)))
    print("assert chitchat_count=%d" % report["buckets"]["chitchat"])
    print("assert category_all_ge_4=%s" % ("yes" if all(report["categories"][c]["total"] >= 4 for c in CATEGORIES) else "no"))
    print("assert single_bucket_balanced=%s sum=%d" % (
        "yes" if all(report["categories"][c]["single"] == 4 for c in CATEGORIES) else "no",
        sum(report["categories"][c]["single"] for c in CATEGORIES)))
    print("urgency " + " ".join("%s=%d" % (u, report["urgency"][u]) for u in URGENCY_LEVELS))
    print("safety_all_high=%s" % ("yes" if not report["safety_violations"] else "no"))
    print("money_forbidden=%d/%d" % (len(report["money_ok"]), len(report["money_ids"])))
    for msg in bad:
        print("FAIL %s" % msg)
    if args.write:
        target = Path(args.write)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(to_markdown(report, suite["suite"]), encoding="utf-8")
        print("written=%s" % target)
    ok = not bad
    print("RESULT: %s" % ("OK" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    # Windows 默认 cp936：先把标准输出钉成 UTF-8，避免中文输出在管道里被按错误编码解码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
