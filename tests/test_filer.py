"""Filer tests, on FAKE files only."""
import datetime as dt
import shutil

import pytest

import filer
import raw_guard
from conftest import EXAMPLE, POD

DAY = dt.date(2026, 12, 5)


@pytest.fixture
def pod(tmp_path):
    shutil.copy(POD / "examples" / "watchlist_FAKE.csv", tmp_path / "watchlist.csv")
    for t in ("FAKECO", "FAKEB"):
        (tmp_path / "names" / t / "raw").mkdir(parents=True)
    (tmp_path / "inbox").mkdir()
    return tmp_path


def drop(pod, name, text):
    (pod / "inbox" / name).write_text(text)


@pytest.mark.parametrize("fname,text,expect", [
    ("FAKECO 10-Q Q3 2026.txt", "FAKE", ("FAKECO", "SEC", "10Q", "2026Q3")),
    ("fakeco_q3-26_transcript.txt", "FAKE", ("FAKECO", "TRANSCRIPT", "CALL", "2026Q3")),
    ("FAKEB_BBG_EE.csv", "FAKE,1", ("FAKEB", "BBG", "EE", None)),
    ("FAKECO capiq comps FY2027.csv", "FAKE,1", ("FAKECO", "CIQ", "EXPORT", "FY2027")),
    ("Fakebolt shareholder letter.txt", "FAKE", ("FAKEB", "RELEASE", "LETTER", None)),
    # nothing in the name: identified from the text, earliest clue wins (cover page beats a later mention)
    ("download (3).txt", "FAKE\nFORM 10-Q\nFakeCo Inc.\nSee our Form 10-K for risks.", ("FAKECO", "SEC", "10Q", None)),
    ("doc.txt", "FAKE Fakebolt Cloud Q3 2026 Earnings Call\nAs in our Form 10-K...", ("FAKEB", "TRANSCRIPT", "CALL", "2026Q3")),
])
def test_labels(pod, fname, text, expect):
    drop(pod, fname, text)
    lab = filer.label(pod / "inbox" / fname, filer.load_watchlist(pod / "watchlist.csv"))
    assert lab.problem is None
    assert (lab.ticker, lab.source, lab.type, lab.period) == expect


def test_rejects_unknown_and_ambiguous(pod):
    drop(pod, "random notes.txt", "FAKE nothing useful")
    drop(pod, "FAKECO vs FAKEB transcript.txt", "FAKE")
    drop(pod, "FAKECO mystery.txt", "FAKE")
    filed, rejected = filer.file_inbox(pod, DAY)
    why = dict(rejected)
    assert not filed
    assert "no watchlist ticker" in why["random notes.txt"]
    assert "more than one name" in why["FAKECO vs FAKEB transcript.txt"]
    assert "can't tell the source" in why["FAKECO mystery.txt"]
    assert len(list((pod / "inbox").iterdir())) == 3  # rejected files stay put


def test_files_moves_logs_and_locks(pod):
    shutil.copy(EXAMPLE / "raw" / "2026-11-04" / "FAKECO_SEC_10Q_2026Q3.txt", pod / "inbox" / "fakeco 10q.txt")
    filed, rejected = filer.file_inbox(pod, DAY)
    assert not rejected and len(filed) == 1
    dest = pod / "names" / "FAKECO" / "raw" / "2026-12-05" / "FAKECO_SEC_10Q_2026-09-30__fakeco 10q.txt"
    assert dest.exists() and not (pod / "inbox" / "fakeco 10q.txt").exists()
    assert "FAKECO_SEC_10Q" in (pod / "filer_log.csv").read_text()
    assert raw_guard.verify(pod / "names" / "FAKECO")["unlocked"] == []


def test_duplicate_rejected(pod):
    drop(pod, "FAKECO transcript.txt", "FAKE call")
    filer.file_inbox(pod, DAY)
    drop(pod, "FAKECO transcript.txt", "FAKE call")
    filed, rejected = filer.file_inbox(pod, DAY + dt.timedelta(days=1))
    assert not filed and "identical file" in rejected[0][1]


def test_missing_name_folder(pod):
    shutil.rmtree(pod / "names" / "FAKEB")
    drop(pod, "FAKEB transcript.txt", "FAKE")
    _, rejected = filer.file_inbox(pod, DAY)
    assert "new_name.py FAKEB" in rejected[0][1]


def test_dry_run_moves_nothing(pod):
    drop(pod, "FAKECO transcript.txt", "FAKE")
    filed, _ = filer.file_inbox(pod, DAY, dry_run=True)
    assert len(filed) == 1 and (pod / "inbox" / "FAKECO transcript.txt").exists()
