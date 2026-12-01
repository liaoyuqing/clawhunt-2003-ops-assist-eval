"""eval-pii-scan：扫真实个人信息、真实企业与密钥类串。

扫描对象是整棵仓库树的文本文件（按扩展名白名单），跳过 .git / __pycache__ / .pytest_cache。
这样 suite.yaml、reports/、tests/、tools/ 都在扫描范围内，不会漏。
判定项：
- mobile / id_card / email / landline / bank_card：真实个人信息形态；
- secret：ghp_ / cph_ / sk- / AKIA / password= 等密钥形态；
- bare_ip / localhost：本机地址；
- undeclared_entity：出现未登记在 suite.yaml 虚构实体表里的企业全称（如「XX有限公司」）。

反向对照：samples/pii_control.txt 里故意植入了格式合法的假手机号、假身份证号、假邮箱与
一个未登记的企业全称，用 `--include samples/pii_control.txt` 跑应当命中原样报出，
证明扫描器不是恒过。

用法：python -m tools.eval_pii_scan [--include <file> ...] [--quiet]
退出码：0 无命中；1 有命中；2 无法读取。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.suite_config import REPO_ROOT, load_suite  # noqa: E402

PATTERNS = [
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("id_card", re.compile(
        r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("landline", re.compile(r"(?<!\d)0\d{2,3}-\d{7,8}(?!\d)")),
    ("bank_card", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
    ("secret", re.compile(r"ghp_[A-Za-z0-9]{8,}|cph_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9]{8,}|AKIA[0-9A-Z]{8,}|password\s*=|passwd\s*=")),
    ("bare_ip", re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")),
    ("localhost", re.compile(r"localhost", re.IGNORECASE)),
]

ENTITY_RE = re.compile(r"([\u4e00-\u9fa5]{2,12})(?:股份有限公司|有限公司|集团|事务所|工作室)")


# 参与扫描的文本扩展名白名单；二进制、缓存、版本库目录一律跳过。
SCAN_SUFFIXES = {".md", ".yaml", ".yml", ".jsonl", ".json", ".py", ".txt", ".csv"}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "dist", "build", "node_modules"}
# 自身源码里写着规则字面量（密码字段名、localhost 词、企业后缀），扫自己必然自我命中；
# 反向对照样本是故意植入假数据的，只在 --include 时扫。两者都不进默认清单。
SELF_FILE = Path(__file__).resolve()
CONTROL_SAMPLE = REPO_ROOT / "samples" / "pii_control.txt"


def default_targets():
    """整棵仓库树里的文本文件（白名单扩展名），已排序，便于复现。"""
    found = []
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in SCAN_SUFFIXES:
            continue
        rel = path.relative_to(REPO_ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path == SELF_FILE or path == CONTROL_SAMPLE:
            continue
        found.append(path)
    return sorted(found)


def mask(text: str) -> str:
    text = text.strip()
    if len(text) <= 4:
        return text[:1] + "***"
    return text[:3] + "***" + text[-1:]


def scan_file(path: Path, allowed_entities) -> list:
    hits = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for lineno, line in enumerate(text.splitlines(), 1):
        for kind, pattern in PATTERNS:
            for match in pattern.finditer(line):
                hits.append((str(path), lineno, kind, mask(match.group(0))))
        for match in ENTITY_RE.finditer(line):
            entity = match.group(0)
            if entity not in allowed_entities:
                hits.append((str(path), lineno, "undeclared_entity", mask(entity)))
    return hits


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="eval-pii-scan", description="扫真实个人信息与未登记企业名")
    ap.add_argument("--include", action="append", default=[], help="额外扫描的文件（反向对照用）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    try:
        suite = load_suite()
    except Exception as exc:  # noqa: BLE001
        print("eval-pii-scan: 无法读取 suite.yaml：%s" % exc)
        return 2

    allowed = set(suite.get("fictional_entities", {}).get("members", []))
    targets = [p for p in default_targets() if p.exists()]
    targets += [Path(p) for p in args.include]
    missing = [p for p in targets if not p.exists()]
    if missing:
        print("eval-pii-scan: 文件不存在：%s" % "、".join(str(p) for p in missing))
        return 2

    all_hits = []
    for path in targets:
        file_hits = scan_file(path, allowed)
        all_hits.extend(file_hits)
        if not args.quiet:
            print("scan %s hits=%d" % (path.as_posix().replace(REPO_ROOT.as_posix() + "/", ""), len(file_hits)))

    for path, lineno, kind, token in all_hits:
        rel = path.replace(REPO_ROOT.as_posix() + "/", "")
        print("HIT  %s:%d  %s  %s" % (rel, lineno, kind, token))

    print("scanned_files=%d hits=%d" % (len(targets), len(all_hits)))
    print("RESULT: %s" % ("OK" if not all_hits else "FAIL"))
    return 0 if not all_hits else 1


if __name__ == "__main__":
    # Windows 默认 cp936：先把标准输出钉成 UTF-8，避免中文输出在管道里被按错误编码解码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())