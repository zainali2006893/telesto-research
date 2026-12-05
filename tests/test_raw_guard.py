"""Raw guard tests, on FAKE data only."""
import os
import shutil

import pytest

import raw_guard
from conftest import EXAMPLE


@pytest.fixture
def name_dir(tmp_path):
    d = tmp_path / "FAKECO"
    shutil.copytree(EXAMPLE / "raw", d / "raw")
    return d


def test_lock_then_verify_clean(name_dir):
    added = raw_guard.lock(name_dir)
    assert len(added) == len([p for p in (EXAMPLE / "raw").rglob("*") if p.is_file()])
    probs = raw_guard.verify(name_dir)
    assert not any(probs[k] for k in ("changed", "missing", "unlocked"))
    f = name_dir / "raw" / "2026-11-04" / "FAKECO_SEC_10Q_2026Q3.txt"
    assert not os.access(f, os.W_OK) or os.geteuid() == 0  # read-only (root ignores it)


def test_detects_change_and_refuses_relock(name_dir):
    raw_guard.lock(name_dir)
    f = name_dir / "raw" / "2026-08-05" / "FAKECO_SEC_10Q_2026Q2.txt"
    f.chmod(0o644)
    f.write_text("changed")
    assert raw_guard.verify(name_dir)["changed"] == ["2026-08-05/FAKECO_SEC_10Q_2026Q2.txt"]
    with pytest.raises(SystemExit):
        raw_guard.lock(name_dir)


def test_new_and_undated_files(name_dir):
    raw_guard.lock(name_dir)
    (name_dir / "raw" / "loose.txt").write_text("x")
    probs = raw_guard.verify(name_dir)
    assert probs["unlocked"] == ["loose.txt"] and probs["undated"] == ["loose.txt"]
