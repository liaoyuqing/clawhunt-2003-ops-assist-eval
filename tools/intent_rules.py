"""意图判定规则：留言 -> 8 类意图 / 紧急度 / 转交角色。

本模块是 docs/intents.md「判定说明」的机器可执行版本，被 echo 基线适配器与
eval-lint 的金标自检共用，保证「文档怎么写、代码怎么判、金标怎么标」三者一致：

- classify()：按 suite.yaml priority.order 逐类做关键词优先匹配，先命中者为主意图；
- detect_all()：按同一顺序返回全部命中意图，用于多意图用例；
- urgency_of() / handoff_of()：严格按 suite.yaml 的 urgency_policy / handoff_policy 执行。
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from tools.suite_config import CATEGORY_PRIORITY, safety_hit

CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "投诉": [
        "投诉", "太差", "态度", "没人管", "没人处理", "三天", "到底", "离谱",
        "受不了", "说法", "曝光", "上级", "主管", "赔偿", "不满", "怎么回事",
    ],
    "报修": [
        "坏了", "失灵", "不亮", "不制冷", "不制热", "漏水", "渗水", "滴水", "积水",
        "堵了", "跳闸", "投影", "屏幕", "空调", "门禁", "电梯", "灯管", "插座",
        "饮水机", "水龙头", "天花板", "玻璃", "噪音", "维修", "报修", "工单", "货梯",
        "师傅", "网线", "断网",
    ],
    "发票": ["发票", "开票", "专票", "普票", "税号", "报销", "行程单", "抬头"],
    "访客登记": [
        "访客", "来访", "登记", "通行证", "门禁卡", "停车", "车牌", "前台", "访客证",
    ],
    "会议室预订": [
        "会议室", "洽谈室", "路演厅", "预订", "预定", "改期", "改到", "取消预订",
        "加订", "包场", "容纳",
    ],
    "活动咨询": [
        "活动", "沙龙", "论坛", "报名", "议程", "嘉宾", "回放", "名额", "分享会",
        "茶歇", "参加",
    ],
    "续约咨询": [
        "续约", "续签", "到期", "合同", "年付", "会员费", "押金", "退租", "工位",
        "涨价", "续费",
    ],
    "其他": [],
}


def detect_all(message: str) -> List[str]:
    """按优先级返回命中的意图列表；无命中时返回 ["其他"]。"""
    hits: List[str] = []
    for category in CATEGORY_PRIORITY:
        if category == "其他":
            continue
        if any(word in message for word in CATEGORY_KEYWORDS[category]):
            hits.append(category)
    if not hits:
        hits.append("其他")
    return hits


def classify(message: str) -> str:
    """主意图：优先级最高的命中意图。"""
    return detect_all(message)[0]


def urgency_of(category: str, message: str) -> str:
    """紧急度：安全类一律 high；其余按类别固定档位。"""
    if safety_hit(message):
        return "high"
    if category in ("投诉",):
        return "high"
    if category in ("报修", "会议室预订", "发票", "访客登记"):
        return "medium"
    return "low"


def handoff_of(category: str, message: str) -> Tuple[bool, str | None]:
    """是否需要转交及转交角色；续约里的退费、押金结算转财务。"""
    table = {
        "报修": (True, "设施运维"),
        "会议室预订": (True, "前台礼宾"),
        "发票": (True, "财务结算"),
        "访客登记": (True, "前台礼宾"),
        "活动咨询": (False, None),
        "续约咨询": (True, "招商顾问"),
        "投诉": (True, "会员成功"),
        "其他": (False, None),
    }
    need, role = table[category]
    if category == "续约咨询" and ("退费" in message or "押金" in message):
        role = "财务结算"
    return need, role


def secondary_keyword(category: str) -> str:
    """多意图草稿里复述次要意图时使用的名词。"""
    return {
        "报修": "报修",
        "会议室预订": "会议室",
        "发票": "发票",
        "访客登记": "访客登记",
        "活动咨询": "活动",
        "续约咨询": "续约",
        "投诉": "投诉",
        "其他": "其他",
    }[category]
