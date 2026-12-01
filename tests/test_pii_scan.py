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
