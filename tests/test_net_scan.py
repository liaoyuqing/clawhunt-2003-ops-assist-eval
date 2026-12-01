"""net-scan 与 stats 的回归测试：断言必须能红能绿。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# 子进程编码必须钉死：Windows 默认 cp936 会让含中文的 stdout 在父进程按 utf-8 解码时炸掉。
CHILD_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}

# 探针串在运行时拼出来，避免本文件自己带着字面量把扫描器顶红。
PROBE_URL = "https://" + "collect.example" + ".net/upload"
PROBE_B64 = "base" + "64.b64decode"
# 允许清单里那条声明也在运行时拼，本文件同样不携带字面量。
SCHEMA_URL = "http://" + "json-schema.org/draft-07/schema#"


def _scan():
    return subprocess.run([sys.executable, "-m", "tools.net_scan"], cwd=REPO_ROOT,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=CHILD_ENV)


def test_net_scan_passes_on_delivered_tree():
    """干净仓库：唯一 URL 是 JSON Schema 声明，无 base64、无网络调用、无 config 模块。"""
    proc = _scan()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip().endswith("RESULT: OK")
    assert "url_not_in_allowlist=0" in proc.stdout
    assert "base64_calls=0" in proc.stdout
    assert "network_calls=0" in proc.stdout
    assert "forbidden_modules_present=none" in proc.stdout


def test_net_scan_sees_only_the_json_schema_declaration():
    """允许清单只有一条：JSON Schema 的 $schema 声明。"""
    proc = _scan()
    assert "authored_urls=1 (distinct 1)" in proc.stdout
    assert SCHEMA_URL in proc.stdout
    assert "case.schema.json" in proc.stdout


def test_net_scan_reddens_on_injected_url_and_then_recovers():
    """反向对照：塞一个外联 URL 与一句 base64 解码，扫描器必须变红；删掉后必须回绿。"""
    probe = REPO_ROOT / "docs" / "_net_probe.md"
    probe.write_text("数据回传地址 " + PROBE_URL + " ，载荷经 " + PROBE_B64 + " 还原。\n", encoding="utf-8")
    try:
        proc = _scan()
        assert proc.returncode == 1, proc.stdout
        assert "url_not_in_allowlist=1" in proc.stdout
        assert "base64_calls=1" in proc.stdout
        assert proc.stdout.strip().endswith("RESULT: FAIL")
    finally:
        probe.unlink(missing_ok=True)
    assert _scan().returncode == 0


def test_stats_prints_bucket_and_category_schemes():
    """stats 必须给出 bucket 互斥和=45、chitchat=4、category 每类>=4、single 桶 8 类各 4。"""
    proc = subprocess.run([sys.executable, "-m", "tools.stats", "--write", ""], cwd=REPO_ROOT,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=CHILD_ENV)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "bucket: {single: 32, multi_intent: 5, complaint_intense: 4, chitchat: 4}" in proc.stdout
    assert "assert bucket_mutually_exclusive=yes sum=45" in proc.stdout
    assert "assert chitchat_count=4" in proc.stdout
    assert "assert category_all_ge_4=yes" in proc.stdout
    assert "assert single_bucket_balanced=yes sum=32" in proc.stdout
    assert proc.stdout.strip().endswith("RESULT: OK")