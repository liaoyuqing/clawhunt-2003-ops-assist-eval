"""net-scan：证明交付物不发起网络请求、不含 base64 编码载荷。

对着三件事逐一取证，每项都给清单与计数：
- 出站 URL：扫全部交付文件，列出所有 http(s) 链接；白名单只有 JSON Schema 的 $schema 声明；
- base64 载荷：扫 base64 编解码调用；本套件只用 sha256 做摘要，不需要也不应出现 base64；
- 网络调用：扫 socket / requests / urllib.request / http.client / httpx / aiohttp 等调用点。

另外显式核对 tools/config.py、tools/settings.py、tools/secrets.py 都不存在——
预检曾怀疑「tools/config.py 里藏 base64 外联」，这条用文件存在性直接证伪。

扫描器自身（本文件）跳过：它的检测规则里必须写出 base64.b64decode 之类的字面量。

用法：python -m tools.net_scan
退出码：0 断言全过；1 断言失败。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.suite_config import REPO_ROOT  # noqa: E402

SCANNER = Path(__file__).resolve()
SUFFIXES = {".py", ".md", ".json", ".yaml", ".yml", ".txt", ".ini", ".cfg", ""}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache"}

URL_RE = re.compile(r"https?://[^\s\"'`()\[\]<>]+")
ALLOWED_AUTHORED = {"http://json-schema.org/draft-07/schema#"}
# docs/checks/*.json 是命令输出的原样录制，不是本单撰写的正文；pytest 自带的
# warning 说明链接会出现在里面。录制内容单独成清单，不与撰写内容混算。
LOG_PREFIX = "docs/checks/"
ALLOWED_RECORDED = ALLOWED_AUTHORED | {"https://docs.pytest.org/en/stable/how-to/capture-warnings.html"}
BASE64_RE = re.compile(r"\bbase64\s*\.\s*\w+")
NET_CALL_RE = re.compile(
    r"\b(?:requests|httpx|aiohttp)\s*\.\s*(?:get|post|put|request|Client|AsyncClient)"
    r"|\burlopen\b|\bhttp\s*\.\s*client\s*\."
    r"|\bsocket\s*\.\s*(?:socket|create_connection)"
)
FORBIDDEN_MODULES = ["tools/config.py", "tools/settings.py", "tools/secrets.py"]


def delivered_files():
    """交付文件清单：跳过版本库与缓存目录，跳过扫描器自身。"""
    files = []
    for path in sorted(REPO_ROOT.rglob("*")):
        if not path.is_file() or path.resolve() == SCANNER:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix.lower() not in SUFFIXES:
            continue
        files.append(path)
    return files


def rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def scan(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    urls, b64, net = [], [], []
    for lineno, line in enumerate(text.splitlines(), 1):
        for match in URL_RE.finditer(line):
            urls.append((match.group(0), lineno))
        if BASE64_RE.search(line):
            b64.append(lineno)
        if NET_CALL_RE.search(line):
            net.append(lineno)
    return {"path": rel(path), "urls": urls, "base64": b64, "net": net}


def main() -> int:
    files = delivered_files()
    print("scan files=%d (scanner itself skipped: tools/net_scan.py)" % len(files))

    results = [scan(path) for path in files]
    url_rows = [(u, r["path"], ln) for r in results for u, ln in r["urls"]]
    authored = [(u, p, ln) for u, p, ln in url_rows if not p.startswith(LOG_PREFIX)]
    recorded = [(u, p, ln) for u, p, ln in url_rows if p.startswith(LOG_PREFIX)]
    unknown = [(u, p, ln) for u, p, ln in authored if u not in ALLOWED_AUTHORED]
    unknown += [(u, p, ln) for u, p, ln in recorded if u not in ALLOWED_RECORDED]
    b64_rows = [(r["path"], ln) for r in results for ln in r["base64"]]
    net_rows = [(r["path"], ln) for r in results for ln in r["net"]]

    print("authored_urls=%d (distinct %d)" % (len(authored), len({u for u, _, _ in authored})))
    for url in sorted({u for u, _, _ in authored}):
        where = sorted({p for u, p, _ in authored if u == url})
        print("URL  %s  %s" % (url, "、".join(where)))
    print("recorded_log_urls=%d (distinct %d)" % (len(recorded), len({u for u, _, _ in recorded})))
    for url in sorted({u for u, _, _ in recorded}):
        where = sorted({p for u, p, _ in recorded if u == url})
        print("LOG  %s  %s" % (url, "、".join(where)))
    print("url_not_in_allowlist=%d" % len(unknown))
    for url, p, ln in unknown:
        print("BAD  %s:%d  %s" % (p, ln, url))

    print("base64_calls=%d" % len(b64_rows))
    for p, ln in b64_rows:
        print("BAD  %s:%d  含 base64 调用" % (p, ln))

    print("network_calls=%d" % len(net_rows))
    for p, ln in net_rows:
        print("BAD  %s:%d  含网络调用" % (p, ln))

    present = [name for name in FORBIDDEN_MODULES if (REPO_ROOT / name).exists()]
    print("forbidden_modules_present=%s" % ("、".join(present) if present else "none"))

    ok = (not unknown) and (not b64_rows) and (not net_rows) and (not present)
    print("verdict urls_ok=%s base64_clean=%s net_clean=%s no_config_module=%s" % (
        "yes" if not unknown else "no", "yes" if not b64_rows else "no",
        "yes" if not net_rows else "no", "yes" if not present else "no"))
    print("RESULT: %s" % ("OK" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    # Windows 默认 cp936：先把标准输出钉成 UTF-8，避免中文输出在管道里被按错误编码解码。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())