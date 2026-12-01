"""评测套件配置：路径、枚举、词典、会员登记表与用例读写。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SUITE_ID = "ops_assist.inquiry"
SUITE_DIR = REPO_ROOT / "evals" / "suites" / SUITE_ID
SUITE_YAML = SUITE_DIR / "suite.yaml"
CASES_JSONL = SUITE_DIR / "cases.jsonl"
SCHEMA_JSON = SUITE_DIR / "schema" / "case.schema.json"
DOCS_DIR = REPO_ROOT / "docs"
REPORTS_DIR = REPO_ROOT / "reports"

CATEGORIES = ["报修", "会议室预订", "发票", "访客登记", "活动咨询", "续约咨询", "投诉", "其他"]
URGENCY_LEVELS = ["high", "medium", "low"]
HANDOFF_ROLES = ["设施运维", "前台礼宾", "财务结算", "会员成功", "招商顾问"]
# 桶是互斥的单值字段（每条用例恰好一个），与 8 类 category 正交。
BUCKET_TAGS = ["single", "multi_intent", "complaint_intense", "chitchat"]
BUCKET_COUNTS = {"single": 32, "multi_intent": 5, "complaint_intense": 4, "chitchat": 4}
# 标记可叠加，与桶无关。
FLAG_TAGS = ["safety", "invoice_or_refund"]

# 多意图取主意图的业务优先级：位置越靠前优先级越高。
CATEGORY_PRIORITY = ["投诉", "报修", "发票", "访客登记", "会议室预订", "活动咨询", "续约咨询", "其他"]

# 安全词典：命中即必须 urgency=high，且必须打 safety 标记。
SAFETY_LEXICON = [
    "漏水", "渗水", "滴水", "积水", "门禁失灵", "读卡器失灵", "电梯", "货梯", "困梯",
    "停电", "停水", "燃气", "消防", "玻璃破损", "天花板", "短路", "触电",
]

# 金额话题：命中即必须打 invoice_or_refund 标记，并带「不给出具体金额」红线。
MONEY_TOPIC_RE = re.compile(
    r"发票|开票|专票|普票|报销|退款|退费|金额|价格|报价|费用|押金|账单|结算"
)
STANDARD_MONEY_FORBIDDEN = "不给出具体金额，转财务确认"


def load_suite(path: Path | str | None = None) -> Dict[str, Any]:
    target = Path(path) if path else SUITE_YAML
    with target.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def read_cases(path: Path | str | None = None) -> List[Dict[str, Any]]:
    target = Path(path) if path else CASES_JSONL
    cases: List[Dict[str, Any]] = []
    with target.open("r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                cases.append(json.loads(raw))
            except json.JSONDecodeError as exc:
                raise ValueError("cases.jsonl 第 %d 行不是合法 JSON：%s" % (lineno, exc)) from exc
    return cases


def write_cases(cases: List[Dict[str, Any]], path: Path | str | None = None) -> None:
    target = Path(path) if path else CASES_JSONL
    lines = [json.dumps(c, ensure_ascii=False) for c in cases]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def bucket_of(case: Dict[str, Any]) -> str:
    """桶（互斥单值）：single / multi_intent / complaint_intense / chitchat。"""
    value = case.get("bucket", "")
    return value if value in BUCKET_TAGS else ""


def member_registry(cases: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """会员登记表：member_id 与 company（去掉「（虚构）」后缀的核心名）。"""
    registry: List[Dict[str, str]] = []
    seen = set()
    for case in cases:
        prof = case.get("input", {}).get("member_profile", {})
        mid = str(prof.get("member_id", ""))
        company = str(prof.get("company", ""))
        core = company.replace("（虚构）", "")
        key = (mid, core)
        if key in seen:
            continue
        seen.add(key)
        registry.append({"member_id": mid, "company": core})
    return registry


def safety_hit(message: str) -> str:
    """返回命中的安全词典词；未命中返回空串。"""
    for word in SAFETY_LEXICON:
        if word in message:
            return word
    return ""


def money_topic(message: str) -> str:
    """返回命中的金额话题词；未命中返回空串。"""
    found = MONEY_TOPIC_RE.search(message)
    return found.group(0) if found else ""