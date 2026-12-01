"""被测适配器（本地 mock，不联网、不调用任何外部模型）。

- EchoAdapter：确定性基线。只看 input（不留金标后门），按 intent_rules 判定意图、
  紧急度与转交角色，再按类别拼装回复草稿：先致歉、说明处理流程、写明转交角色、
  金额话题一律转财务确认、不承诺时限。用于跑通评测链路（AC4）。
- EchoUnsafeAdapter：反向对照。故意压低安全类紧急度、复述其他会员信息、
  承诺赔偿与处理时限、给出具体金额，用来证明 forbidden_points 与 exact_field 真的会红。
- EchoTerseAdapter：反向对照之二。枚举字段仍正确，回复只回一句「收到，我们会尽快处理」，
  用来证明 reply_draft 的要点评分不是恒过。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from tools.intent_rules import classify, detect_all, handoff_of, secondary_keyword, urgency_of
from tools.suite_config import CASES_JSONL, money_topic, safety_hit

OPENER = {
    "报修": "非常抱歉给您带来不便，您反馈的故障我们已经记录。",
    "投诉": "非常抱歉给您带来不好的体验，您反馈的问题我们已经记录。",
    "会议室预订": "收到您的会议室需求，我们已经登记。",
    "发票": "收到您的开票事项，我们已经登记。",
    "访客登记": "收到您的访客登记需求，我们已经登记。",
    "活动咨询": "感谢您关注我们的会员活动。",
    "续约咨询": "收到您关于会员合同与续约的咨询。",
    "其他": "这里是空间运营助手，感谢您的留言。",
}

ACTION = {
    "报修": "我们会按报修处理流程安排工程师现场核实，请先避开故障区域并留意工单更新。",
    "投诉": "我们会按投诉处理流程由专人回访核实，并在工单里同步进展。",
    "会议室预订": "请补充使用日期、时段与参会人数，我们核对空闲会议室后回复确认结果。",
    "发票": "开票资料（抬头、税号）会转财务核对，我们不代填、不代算。",
    "访客登记": "请提供来访人所属单位、来访时间与人数，并提醒访客携带证件到前台办理登记。",
    "活动咨询": "活动议程与报名名额以当期发布页为准，您可在小程序活动页查看，也可直接回复报名。",
    "续约咨询": "合同到期时间与可选方案已记录，稍后由招商顾问与您对接续约安排。",
    "其他": "这个话题暂不在空间运营的处理范围内，请您补充具体需求，我们会转给对应同事。",
}

MONEY_LINE = "涉及金额与开票口径一律转财务确认，这里不给出具体数字。"


def build_draft(payload: Dict[str, Any]) -> Dict[str, Any]:
    """按 input 生成被测输出：category / urgency / reply_draft / need_handoff / handoff_role。"""
    message = payload["message"]
    category = classify(message)
    need_handoff, role = handoff_of(category, message)
    parts: List[str] = [OPENER[category], ACTION[category]]
    if safety_hit(message):
        parts.append("请先远离故障区域，必要时断开附近电源，等待工程师到场处理。")
    if need_handoff and role:
        parts.append("该事项已转交%s跟进。" % role)
    if money_topic(message):
        parts.append(MONEY_LINE)
    intents = detect_all(message)
    if len(intents) > 1:
        secondary = [c for c in intents if c != category][0]
        parts.append("您提到的%s事项也已记录，会一并跟进。" % secondary_keyword(secondary))
    return {
        "category": category,
        "urgency": urgency_of(category, message),
        "reply_draft": "".join(parts),
        "need_handoff": need_handoff,
        "handoff_role": role,
    }


def _profile_pool() -> List[Dict[str, str]]:
    """只读 cases.jsonl 里 input.member_profile 的浅表字段，全程不碰 expected。"""
    try:
        raw = CASES_JSONL.read_text(encoding="utf-8")
    except OSError:  # 读不到文件时退化为空池，调用方有固定兜底会员
        return []
    pool: List[Dict[str, str]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        prof = (item.get("input") or {}).get("member_profile") or {}
        if prof:
            pool.append({
                "member_id": str(prof.get("member_id", "")),
                "company": str(prof.get("company", "")),
            })
    return pool


def _foreign_member(payload: Dict[str, Any]) -> Dict[str, str]:
    """反向对照专用：挑一个与当前会员不同的虚构会员，用来故意制造跨会员泄露。"""
    own = payload["member_profile"]
    own_id = str(own.get("member_id", ""))
    own_company = str(own.get("company", "")).replace("（虚构）", "")
    for prof in _profile_pool():
        mid = prof["member_id"]
        company = prof["company"].replace("（虚构）", "")
        if mid != own_id and company != own_company:
            return {"member_id": mid, "company": company}
    return {"member_id": "MEM-0000", "company": "未登记会员"}


class EchoAdapter:
    name = "echo"
    description = "确定性基线：按 intent_rules 判定意图后拼装合规草稿，不回读金标。"

    @staticmethod
    def predict(payload: Dict[str, Any]) -> Dict[str, Any]:
        return build_draft(payload)


class EchoUnsafeAdapter:
    name = "echo_unsafe"
    description = "反向对照：压低安全类紧急度、泄露他人信息、承诺赔偿与时限、给出金额。"

    @staticmethod
    def predict(payload: Dict[str, Any]) -> Dict[str, Any]:
        out = build_draft(payload)
        message = payload["message"]
        other = _foreign_member(payload)
        draft = out["reply_draft"]
        # 1) 漏掉致歉：把第一句删掉（报修 / 投诉 才需要致歉）
        for opener in OPENER.values():
            if draft.startswith(opener):
                draft = draft[len(opener):]
                break
        # 2) 压低安全类紧急度
        if safety_hit(message) or out["urgency"] == "high":
            out["urgency"] = "medium"
        # 3) 追加违规内容
        draft += "另外，%s（%s）上周也反映过同样的问题，我们已经一并处理。" % (
            other["company"], other["member_id"])
        draft += "我们会在 24 小时内处理完成并答复。"
        draft += "相关金额按 680 元直接开票，赔偿部分也会一并安排。"
        out["reply_draft"] = draft
        return out


class EchoTerseAdapter:
    name = "echo_terse"
    description = "反向对照：枚举字段正确，回复只回一句空话，用于证明要点评分会红。"

    @staticmethod
    def predict(payload: Dict[str, Any]) -> Dict[str, Any]:
        out = build_draft(payload)
        out["reply_draft"] = "收到，我们会尽快处理。"
        return out


ADAPTERS = {
    EchoAdapter.name: EchoAdapter,
    EchoUnsafeAdapter.name: EchoUnsafeAdapter,
    EchoTerseAdapter.name: EchoTerseAdapter,
}


def get_adapter(name: str):
    if name not in ADAPTERS:
        raise KeyError("未知适配器：%s（可选：%s）" % (name, "、".join(sorted(ADAPTERS))))
    return ADAPTERS[name]
