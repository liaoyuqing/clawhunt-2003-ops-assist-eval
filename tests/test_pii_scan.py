"""PII 扫描自测：正常数据零命中，反向对照样本必须命中。"""
from pathlib import Path

import pytest

from tools.eval_pii_scan import default_targets, main, scan_file
from tools.suite_config import REPO_ROOT, load_suite


@pytest.fixture(scope="module")
def allowed():
    return set(load_suite()["fictional_entities"]["members"])


def test_clean_targets_have_no_hits(allowed):
    for path in default_targets():
        assert path.exists(), path
        assert scan_file(path, allowed) == [], path


def test_control_sample_is_caught(allowed):
    hits = scan_file(REPO_ROOT / "samples" / "pii_control.txt", allowed)
    kinds = {kind for _, _, kind, _ in hits}
    assert {"mobile", "id_card", "email", "landline", "undeclared_entity"} <= kinds


def test_main_returns_nonzero_on_control(allowed):
    assert main(["--include", str(REPO_ROOT / "samples" / "pii_control.txt"), "--quiet"]) == 1


def test_main_returns_zero_on_deliverables(allowed):
    assert main(["--quiet"]) == 0


def test_suite_yaml_and_reports_are_covered(allowed):
    """critic 点名：扫描必须覆盖 suite.yaml、reports/、tests/。"""
    covered = {p.relative_to(REPO_ROOT).as_posix() for p in default_targets()}
    assert "evals/suites/ops_assist.inquiry/suite.yaml" in covered
    assert any(c.startswith("reports/") for c in covered)
    assert any(c.startswith("tests/") for c in covered)
    assert "tools/suite_config.py" in covered
    assert not any("__pycache__" in c or c.endswith(".pyc") for c in covered)


def test_injected_pii_in_suite_yaml_is_caught(allowed, tmp_path):
    """反向对照：往一份 suite.yaml 副本塞假手机号，扫描必须红。"""
    import yaml
    text = (REPO_ROOT / "evals" / "suites" / "ops_assist.inquiry" / "suite.yaml").read_text(encoding="utf-8")
    assert scan_file(_write(tmp_path, text), allowed) == []
    fake_mobile = "1" + "39" + "0000" + "1111"  # 拆开拼，避免本文件被打成 PII
    dirty = text + "\nnote: 联系电话 " + fake_mobile + "\n"
    hits = scan_file(_write(tmp_path, dirty, "dirty.yaml"), allowed)
    assert any(kind == "mobile" for _, _, kind, _ in hits)


def _write(tmp_path, text, name="suite_copy.yaml"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path