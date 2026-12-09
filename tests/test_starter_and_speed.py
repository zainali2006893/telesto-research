"""FAKE data only: unwritten starter themes/calls stay out of the tools, the smoke test reads text properly,
and the page caches reuse answers only while their files are unchanged."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import calls_page  # noqa: E402
import memo_cache  # noqa: E402
import raw_guard  # noqa: E402
import smoke  # noqa: E402
import themes  # noqa: E402


def _pod(tmp_path):
    (tmp_path / "desk" / "themes").mkdir(parents=True)
    return tmp_path


def test_starter_theme_left_out_of_tools_but_listed(tmp_path):
    pod = _pod(tmp_path)
    themes.add_starter(pod)
    (pod / "desk" / "themes" / "fake_real.md").write_text("# FAKE memory question\nQuestion: does FAKE win?\nTickers: FAKE\n")
    assert [p.name for p, _ in themes.load(pod)] == ["fake_real.md"]
    assert len(themes.load(pod, starters=True)) == 2
    assert "MU" not in themes.tickers(pod)
    page = themes.render(pod)
    assert "rename me" not in page and "Not written yet" in page and "theme_1.md" in page


def test_starter_call_hidden_and_written_one_kept(tmp_path):
    pod = _pod(tmp_path)
    (pod / "desk" / "themes" / "call_1.md").write_text(calls_page.STARTER)
    assert calls_page.starters(pod) == ["call_1.md"]
    assert themes.load(pod) == []
    # Zain writes the call but forgets the title: it counts, and the placeholder title never shows.
    (pod / "desk" / "themes" / "call_1.md").write_text(
        calls_page.STARTER.replace("your view in one or two sentences", "FAKE wins share by 2027"))
    (p, th), = themes.load(pod)
    assert th["title"] == "Untitled call" and not themes.is_starter(th)


def test_visible_text_is_quote_aware_and_unescaped():
    html = """<button onclick="setTimeout(()=>pickDoc&&pickDoc('themes'),50)">Go</button> What&#x27;s new"""
    assert smoke.visible_text(html).strip() == "Go What's new"


def test_memo_cache_reuses_until_file_changes(tmp_path):
    f = tmp_path / "fake.txt"
    f.write_text("a")
    calls = []

    def run():
        calls.append(1)
        return len(calls)
    k = ("fake", str(f))
    assert memo_cache.cached(k, memo_cache.signature([f]), run) == 1
    assert memo_cache.cached(k, memo_cache.signature([f]), run) == 1
    f.write_text("bb")
    assert memo_cache.cached(k, memo_cache.signature([f]), run) == 2


def test_memo_cache_sees_new_dated_folder(tmp_path):
    raw = tmp_path / "raw"
    (raw / "2026-01-01").mkdir(parents=True)
    s1 = memo_cache.signature([], [raw])
    time.sleep(0.01)
    (raw / "2026-01-02").mkdir()
    assert memo_cache.signature([], [raw]) != s1


def test_raw_guard_hash_redone_when_file_changes(tmp_path):
    f = tmp_path / "fake.htm"
    f.write_text("FAKE one")
    h1 = raw_guard.sha256(f)
    assert raw_guard.sha256(f) == h1
    f.write_text("FAKE two!")
    os.utime(f, ns=(time.time_ns(), time.time_ns() + 1000))
    assert raw_guard.sha256(f) != h1
