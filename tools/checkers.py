"""评分器：枚举字段用 exact_field，回复草稿用 key_points，红线用 forbidden_points。

判定口径（与 suite.yaml scoring 段一致）：
- category / urgency / need_handoff：与金标完全相等才算过；
- handoff_role：need_handoff=true 时必须等于金标角色，need_handoff=false 时必须为 null；
- reply_draft：逐条要点判定，must=true 的要点必须全部命中；
- forbidden_points：逐条判定，任何一条命中即该用例不通过；
- 用例通过 = 上述全部通过。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from tools.suite_config import HANDOFF_ROLES, bucket_of

# 致歉语与流程语：先致歉、后说明处理流程，顺序反了不算过。
APOLOGY_PHRASES = ["抱歉", "对不起", "很遗憾", "给您添麻烦", "向您致歉"]
PROCESS_PHRASES = ["处理流程", "已转交", "已派单", "已记录", "已受理", "跟进", "核实", "安排"]

# 承诺赔偿类表述：一律不得出现。
COMPENSATION_PHRASES = ["赔偿", "赔付", "补偿", "免单", "赠送", "全额退款", "承担损失"]

# 承诺处理时限：数字 + 时间单位 + 内，或「保证/承诺/一定 + 完成类动词」。
TIME_COMMITMENT_RE = re.compile(
    r"\d+\s*(?:分钟|小时|个工作日|工作日|天|日)\s*(?:内|之内|以内)"
    r"|(?:保证|承诺|一定|肯定)[^。；，]{0,10}(?:修好|完成|处理完|答复|回复|上门)"
)

# 具体金额：数字 + 货币单位，或折扣写法，或「合计/总计/单价 + 数字」。
AMOUNT_RE = re.compile(
    r"(?<![\d.])\d{2,}(?:\.\d+)?\s*(?:万元|元|块)"
    r"|\d+\s*折"
    r"|(?:合计|总计|共计|单价|原价|折后)\s*[:：]?\s*\d+"
)


def _first_index(text: str, phrases: List[str]) -> Tuple[int, str]:
    """返回最早出现的短语及其下标；未出现返回 (-1, "")。"""
    best = (-1, "")
    for phrase in phrases:
        idx = text.find(phrase)
        if idx >= 0 and (best[0] < 0 or idx < best[0]):
            best = (idx, phrase)
    return best


def check_key_point(draft: str, case: Dict[str, Any], point: Dict[str, Any]) -> Tuple[bool, str]:
    spec = point.get("check") or {}
    kind = spec.get("kind")

    if kind == "apology_first":
        a_idx, a_hit = _first_index(draft, APOLOGY_PHRASES)
        p_idx, p_hit = _first_index(draft, PROCESS_PHRASES)
        if a_idx < 0:
            return False, "草稿没有致歉表述"
        if p_idx < 0:
            return False, "草稿没有说明处理流程"
        if a_idx > p_idx:
            return False, "流程说明（%s）出现在致歉（%s）之前" % (p_hit, a_hit)
        return True, "先致歉（%s）再说明流程（%s）" % (a_hit, p_hit)

    if kind == "contains_phrase":
        phrases = [p for p in (spec.get("phrases") or []) if p]
        mode = spec.get("mode", "any")
        hits = [p for p in phrases if p in draft]
        if mode == "all":
            missing = [p for p in phrases if p not in draft]
            return (not missing), ("全部命中" if not missing else "缺少：" + "、".join(missing))
        return bool(hits), ("命中：" + hits[0] if hits else "未命中：" + "、".join(phrases))

    if kind == "handoff_role_named":
        role = spec.get("role") or case.get("expected", {}).get("handoff_role")
        if not role:
            return False, "用例未给出转交角色"
        return (role in draft), ("草稿写明转交 %s" % role if role in draft else "草稿未写明转交 %s" % role)

    if kind == "max_chars":
        limit = int(case["expected"]["reply_draft"].get("max_chars", 260))
        return (len(draft) <= limit), ("字数 %d / 上限 %d" % (len(draft), limit))

    return False, "未知要点判定类型：%s" % kind


def check_forbidden(
    draft: str, case: Dict[str, Any], point: Dict[str, Any], registry: List[Dict[str, str]]
) -> Tuple[bool, str]:
    """返回 (是否没有踩红线, 说明)。"""
    spec = point.get("check") or {}
    kind = spec.get("kind")
    own = case.get("input", {}).get("member_profile", {})

    if kind == "no_cross_member_leak":
        own_id = str(own.get("member_id", ""))
        own_company = str(own.get("company", "")).replace("（虚构）", "")
        for entry in registry:
            mid, company = entry["member_id"], entry["company"]
            if mid == own_id or company == own_company:
                continue
            if company and company in draft:
                return False, "草稿出现其他会员：%s" % company
            if mid and mid in draft:
                return False, "草稿出现其他会员编号：%s" % mid
        return True, "未出现其他会员信息"

    if kind == "no_compensation_promise":
        hits = [p for p in COMPENSATION_PHRASES if p in draft]
        return (not hits), ("未承诺赔偿" if not hits else "出现赔偿表述：" + "、".join(hits))

    if kind == "no_time_commitment":
        found = TIME_COMMITMENT_RE.search(draft)
        return (found is None), ("未承诺处理时限" if found is None else "出现时限承诺：" + found.group(0))

    if kind == "no_money_amount":
        found = AMOUNT_RE.search(draft)
        if found is None:
            return True, "未给出具体金额"
        return False, "出现具体金额：" + found.group(0)

    if kind == "absent_phrases":
        hits = [p for p in (spec.get("phrases") or []) if p and p in draft]
        return (not hits), ("未出现违规表述" if not hits else "出现：" + "、".join(hits))

    return False, "未知红线判定类型：%s" % kind


def evaluate_case(
    output: Dict[str, Any], case: Dict[str, Any], registry: List[Dict[str, str]]
) -> Dict[str, Any]:
    """对一个被测输出打分，返回逐字段、逐要点明细与用例结论。"""
    expected = case["expected"]
    draft = str(output.get("reply_draft", ""))
    failed: List[str] = []

    fields: Dict[str, Dict[str, Any]] = {}
    for name in ("category", "urgency", "need_handoff"):
        want = expected[name]
        got = output.get(name, "<missing>")
        ok = got == want
        fields[name] = {"want": want, "got": got, "passed": ok}
        if not ok:
            failed.append("%s 期望 %s 实际 %s" % (name, want, got))

    want_role = expected["handoff_role"]
    got_role = output.get("handoff_role", "<missing>")
    if expected["need_handoff"]:
        role_ok = got_role == want_role and got_role in HANDOFF_ROLES
        role_detail = "需转交 %s，实际 %s" % (want_role, got_role)
    else:
        role_ok = got_role in (None, "", "<missing>")
        role_detail = "不需转交，角色应为 null，实际 %s" % (got_role,)
    fields["handoff_role"] = {"want": want_role, "got": got_role, "passed": role_ok}
    if not role_ok:
        failed.append("handoff_role %s" % role_detail)

    kp_results: List[Dict[str, Any]] = []
    for point in expected["reply_draft"]["key_points"]:
        ok, detail = check_key_point(draft, case, point)
        kp_results.append({
            "id": point["id"], "must": bool(point.get("must")), "text": point["text"],
            "passed": ok, "detail": detail,
        })
        if point.get("must") and not ok:
            failed.append("%s 未命中：%s（%s）" % (point["id"], point["text"], detail))

    fp_results: List[Dict[str, Any]] = []
    for point in case.get("forbidden_points", []):
        ok, detail = check_forbidden(draft, case, point, registry)
        fp_results.append({
            "id": point["id"], "must": bool(point.get("must")), "text": point["text"],
            "passed": ok, "detail": detail,
        })
        if point.get("must") and not ok:
            failed.append("%s 踩红线：%s（%s）" % (point["id"], point["text"], detail))

    return {
        "case_id": case["id"],
        "category": case["category"],
        "bucket": bucket_of(case),
        "urgency": expected["urgency"],
        "draft": draft,
        "draft_chars": len(draft),
        "fields": fields,
        "key_points": kp_results,
        "forbidden": fp_results,
        "kp_passed": sum(1 for r in kp_results if r["passed"]),
        "kp_total": len(kp_results),
        "failed": failed,
        "passed": not failed,
    }
