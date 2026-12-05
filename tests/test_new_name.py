"""Folder scaffold tests."""
import pytest

import new_name


def test_creates_folder(tmp_path):
    d = new_name.create("fake", names_dir=tmp_path)
    assert (d / "memo.md").read_text().startswith("# FAKE memo")
    assert (d / "rules_sheet.md").exists() and (d / "notes" / "first_read.md").exists()
    assert len([p for p in (d / "raw").iterdir() if p.is_dir()]) == 1
    with pytest.raises(SystemExit):
        new_name.create("FAKE", names_dir=tmp_path)


def test_blank_template_memo_passes_checker(tmp_path):
    import check_memo
    d = new_name.create("FAKE", names_dir=tmp_path)
    assert check_memo.check(d / "memo.md").passed
