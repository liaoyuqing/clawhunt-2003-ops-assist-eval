"""check-money：逐条核对「涉及金额的用例都带不给出具体金额红线」（AC3 的机器证据）。

判定：留言命中金额话题（发票 / 开票 / 报销 / 退款 / 金额 / 价格 / 押金 / 账单 / 结算 等）的用例，
`forbidden_points` 里必须有一条 `no_money_amount`，且原文恰好是「不给出具体金额，转财务确认」。

用法：python -m tools.check_money
退出码：0 全部带红线；1 有缺失；2 无法读取。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.suite_config import STANDARD_MONEY_FORBIDDEN, money_topic, read_cases  # noqa: E402


def main(argv=None) -> int:
    try:
        cases = read_cases()
    except Exception as exc:  # noqa: BLE001
        print("check-money: 无法读取用例：%s" % exc)
        return 2

    rows = [c for c in cases if money_topic(c["input"]["message"])]
    missing = []
    for case in rows:
        topic = money_topic(case["input"]["message"])
        hit = [p for p in case["forbidden_points"]
               if p["text"] == STANDARD_MONEY_FORBIDDEN and p["check"]["kind"] == "no_money_amount"]
        print("%s topic=%-4s redline=%s" % (case["id"], topic, "yes" if hit else "no"))
        if not hit:
            missing.append(case["id"])

    print("money_cases=%d missing=%d" % (len(rows), len(missing)))
    if missing:
        print("MISSING %s" % "、".join(missing))
    print("RESULT: %s" % ("OK" if not missing else "FAIL"))
    return 0 if not missing else 1


if __name__ == "__main__":
    # Windows 默认 cp936：先把标准输出钉成 UTF-8，避免中文输出在管道里被按错误编码解码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())