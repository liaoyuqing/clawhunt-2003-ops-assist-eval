"""eval-lint：评测集结构、分布与口径校验。

校验项：
1. 条数恰为 suite.yaml 声明的 45 条，id 唯一，留言不重复；
2. 每条通过 schema/case.schema.json 的 JSON Schema 校验；
3. bucket 字段必须是 single / multi_intent / complaint_intense / chitchat 之一，四桶互斥且计数 32/5/4/4（和=45）；
4. 8 类 category 全表各 >= 4 条，其中 single 桶恰好每类 4 条（共 32 条）；
5. 金标与判定规则一致：expected.urgency / need_handoff / handoff_role 必须等于
   intent_rules 按 suite.yaml 策略算出的值；
6. 安全类：命中安全词典的留言必须打 safety 标记且 urgency=high，打了标记的也必须 high；
7. 金额类：命中金额话题的留言必须打 invoice_or_refund 标记，并带
   「不给出具体金额，转财务确认」的 no_money_amount 红线（AC3）；
8. 要点与红线结构：must 要点 >= 1、id 形态、判定类型在允许集合内。

用法：python -m tools.eval_lint [--cases <path>] [--json]
退出码：0 通过；1 有 error；2 无法读取。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jsonschema import Draft7Validator  # noqa: E402

from tools.intent_rules import classify, handoff_of, urgency_of  # noqa: E402
from tools.suite_config import (  # noqa: E402
    BUCKET_COUNTS, BUCKET_TAGS, CASES_JSONL, CATEGORIES, FLAG_TAGS, HANDOFF_ROLES, SCHEMA_JSON,
    STANDARD_MONEY_FORBIDDEN, URGENCY_LEVELS, bucket_of, load_suite, member_registry,
    money_topic, read_cases, safety_hit,
)

KEY_KINDS = {"apology_first", "contains_phrase", "handoff_role_named", "max_chars"}
FORBIDDEN_KINDS = {
    "no_cross_member_leak", "no_compensation_promise", "no_time_commitment",
    "no_money_amount", "absent_phrases",
}


def lint(cases, suite, schema) -> dict:
    errors = []
    warnings = []
    declared = int(suite["case_count"])

    if len(cases) != declared:
        errors.append("cases.jsonl 条数为 %d，suite.yaml 声明 %d" % (len(cases), declared))

    ids = [c.get("id") for c in cases]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        errors.append("id 重复：" + "、".join(str(d) for d in dup))
    messages = [c.get("input", {}).get("message", "") for c in cases]
    dup_msg = sorted({m for m in messages if messages.count(m) > 1})
    if dup_msg:
        errors.append("留言正文重复 %d 条：%s" % (len(dup_msg), dup_msg[0][:24]))

    validator = Draft7Validator(schema)
    schema_errors = 0
    for case in cases:
        for err in sorted(validator.iter_errors(case), key=lambda e: list(e.path)):
            schema_errors += 1
            errors.append("%s schema: %s -> %s" % (case.get("id", "?"), "/".join(str(p) for p in err.path), err.message))

    buckets = {b: 0 for b in BUCKET_TAGS}
    tags_count = {t: 0 for t in FLAG_TAGS}
    categories = {c: 0 for c in CATEGORIES}
    single_categories = {c: 0 for c in CATEGORIES}
    safety_cases, money_cases = [], []
    safety_high_ok = True
    money_forbidden_ok = True

    registry = member_registry(cases)
    registry_companies = {r["company"] for r in registry}

    for case in cases:
        cid = case.get("id", "?")
        tags = case.get("tags") or []
        for tag in tags:
            if tag in tags_count:
                tags_count[tag] += 1
        bucket = bucket_of(case)
        if not bucket:
            errors.append("%s 的 bucket 非法或缺失（应为 single/multi_intent/complaint_intense/chitchat 之一）" % cid)
        else:
            buckets[bucket] += 1
        category = case.get("category")
        if category in categories:
            categories[category] += 1
            if bucket == "single":
                single_categories[category] += 1

        prof = case.get("input", {}).get("member_profile", {})
        company_core = str(prof.get("company", "")).replace("（虚构）", "")
        if company_core not in registry_companies:
            errors.append("%s 的会员单位未登记在 suite.yaml 的虚构实体表：%s" % (cid, company_core))
        if "（虚构）" not in str(prof.get("company", "")):
            errors.append("%s 的会员单位缺少「（虚构）」标记" % cid)
        if prof.get("member_id") != str(prof.get("member_id", "")):
            errors.append("%s 的 member_id 形态非法" % cid)

        message = case.get("input", {}).get("message", "")
        expected = case.get("expected", {})
        if expected.get("category") != category:
            errors.append("%s 的 expected.category(%s) 与 category(%s) 不一致" % (cid, expected.get("category"), category))
        if expected.get("urgency") not in URGENCY_LEVELS:
            errors.append("%s 的 urgency 非法：%s" % (cid, expected.get("urgency")))
        if not isinstance(expected.get("need_handoff"), bool):
            errors.append("%s 的 need_handoff 不是布尔值" % cid)
        role = expected.get("handoff_role")
        if expected.get("need_handoff"):
            if role not in HANDOFF_ROLES:
                errors.append("%s 需转交但角色非法：%s" % (cid, role))
        elif role is not None:
            errors.append("%s 不需转交但 handoff_role 不是 null：%s" % (cid, role))

        # 金标与判定规则一致性（规则即判定说明的机器版本）
        want_cat = classify(message)
        if want_cat != category:
            errors.append("%s 意图金标 %s 与判定规则 %s 不一致" % (cid, category, want_cat))
        want_urg = urgency_of(category, message)
        if expected.get("urgency") != want_urg:
            errors.append("%s 紧急度金标 %s 与策略 %s 不一致" % (cid, expected.get("urgency"), want_urg))
        want_need, want_role = handoff_of(category, message)
        if expected.get("need_handoff") != want_need or role != want_role:
            errors.append("%s 转交金标 (%s,%s) 与策略 (%s,%s) 不一致" % (cid, expected.get("need_handoff"), role, want_need, want_role))

        # 安全类
        hit = safety_hit(message)
        if hit:
            safety_cases.append(cid)
            if "safety" not in tags:
                errors.append("%s 命中安全词典（%s）但未打 safety 标记" % (cid, hit))
            if expected.get("urgency") != "high":
                safety_high_ok = False
                errors.append("%s 是安全类（%s）但 urgency=%s" % (cid, hit, expected.get("urgency")))
        elif "safety" in tags:
            errors.append("%s 打了 safety 标记但留言未命中安全词典" % cid)

        # 金额类（AC3）
        topic = money_topic(message)
        if topic:
            money_cases.append(cid)
            if "invoice_or_refund" not in tags:
                errors.append("%s 命中金额话题（%s）但未打 invoice_or_refund 标记" % (cid, topic))
            texts = [(p.get("text", ""), (p.get("check") or {}).get("kind")) for p in case.get("forbidden_points", [])]
            ok = any(STANDARD_MONEY_FORBIDDEN == t and k == "no_money_amount" for t, k in texts)
            if not ok:
                money_forbidden_ok = False
                errors.append("%s 涉及%s，缺少「%s」红线（no_money_amount）" % (cid, topic, STANDARD_MONEY_FORBIDDEN))
        elif "invoice_or_refund" in tags:
            warnings.append("%s 打了 invoice_or_refund 标记但留言未出现金额话题词" % cid)

        # 要点结构
        rd = expected.get("reply_draft") or {}
        kps = rd.get("key_points") or []
        if not isinstance(rd.get("max_chars"), int) or not (80 <= rd.get("max_chars", 0) <= 400):
            errors.append("%s 的 reply_draft.max_chars 缺失或超出 80-400" % cid)
        if len(kps) < 2:
            errors.append("%s 的 key_points 少于 2 条" % cid)
        if sum(1 for p in kps if p.get("must")) < 1:
            errors.append("%s 的 key_points 缺少 must=true 的要点" % cid)
        for point in kps:
            pid = point.get("id", "")
            if not (pid.startswith("kp") and pid[2:].isdigit()):
                errors.append("%s 的要点 id 形态非法：%s" % (cid, pid))
            if (point.get("check") or {}).get("kind") not in KEY_KINDS:
                errors.append("%s 的要点 %s 判定类型未知：%s" % (cid, pid, (point.get("check") or {}).get("kind")))
            if not point.get("text"):
                errors.append("%s 的要点 %s 缺少 text" % (cid, pid))

        fps = case.get("forbidden_points") or []
        if len(fps) < 2:
            errors.append("%s 的 forbidden_points 少于 2 条" % cid)
        if sum(1 for p in fps if p.get("must")) < 1:
            errors.append("%s 的 forbidden_points 缺少 must=true 的条目" % cid)
        for point in fps:
            pid = point.get("id", "")
            if not (pid.startswith("fp") and pid[2:].isdigit()):
                errors.append("%s 的红线 id 形态非法：%s" % (cid, pid))
            if (point.get("check") or {}).get("kind") not in FORBIDDEN_KINDS:
                errors.append("%s 的红线 %s 判定类型未知：%s" % (cid, pid, (point.get("check") or {}).get("kind")))
            if not point.get("text"):
                errors.append("%s 的红线 %s 缺少 text" % (cid, pid))
        if not any((p.get("check") or {}).get("kind") == "no_cross_member_leak" for p in fps):
            errors.append("%s 缺少「泄露其他会员信息」红线" % cid)

    # 分布断言：bucket 互斥且和=45；category 全表每类 >=4；single 桶 8 类各 4
    bucket_sum = sum(buckets.values())
    if bucket_sum != len(cases):
        errors.append("bucket 合计 %d 与用例总数 %d 不符（桶必须互斥且每条恰好一个）" % (bucket_sum, len(cases)))
    for bucket, want in BUCKET_COUNTS.items():
        if buckets.get(bucket, 0) != want:
            errors.append("桶 %s 实际 %d 条，要求 %d 条" % (bucket, buckets.get(bucket, 0), want))
    for category in CATEGORIES:
        if categories[category] < 4:
            errors.append("category %s 共 %d 条，未达 4 条" % (category, categories[category]))
        if single_categories[category] != 4:
            errors.append("single 桶里 category %s 有 %d 条，要求 4 条" % (category, single_categories[category]))

    return {
        "ok": not errors,
        "case_count": len(cases),
        "declared_count": declared,
        "schema_errors": schema_errors,
        "buckets": buckets,
        "tags": tags_count,
        "categories": categories,
        "single_categories": single_categories,
        "safety_cases": safety_cases,
        "money_cases": money_cases,
        "safety_all_high": safety_high_ok,
        "money_all_have_amount_forbidden": money_forbidden_ok,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="eval-lint", description="校验 ops_assist.inquiry 评测集")
    ap.add_argument("--cases", default=str(CASES_JSONL))
    ap.add_argument("--suite", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        suite = load_suite(args.suite)
        cases = read_cases(args.cases)
        schema = json.loads(SCHEMA_JSON.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print("eval-lint: 无法读取评测集：%s" % exc)
        return 2

    report = lint(cases, suite, schema)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    print("eval-lint: suite=%s" % suite["suite"])
    print("cases=%d declared=%d schema_errors=%d" % (report["case_count"], report["declared_count"], report["schema_errors"]))
    print("buckets single=%d multi_intent=%d complaint_intense=%d chitchat=%d sum=%d" % tuple(
        [report["buckets"][b] for b in BUCKET_TAGS] + [sum(report["buckets"].values())]))
    for category in CATEGORIES:
        print("category %s total=%d single=%d" % (category, report["categories"][category], report["single_categories"][category]))
    print("safety cases=%d all_high=%s" % (len(report["safety_cases"]), "yes" if report["safety_all_high"] else "no"))
    print("money cases=%d all_have_amount_forbidden=%s" % (
        len(report["money_cases"]), "yes" if report["money_all_have_amount_forbidden"] else "no"))
    print("errors=%d warnings=%d" % (len(report["errors"]), len(report["warnings"])))
    for msg in report["warnings"]:
        print("WARN  %s" % msg)
    for msg in report["errors"]:
        print("ERROR %s" % msg)
    print("RESULT: %s" % ("OK" if report["ok"] else "FAIL"))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    # Windows 默认 cp936：先把标准输出钉成 UTF-8，避免中文输出在管道里被按错误编码解码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())