"""./pod check smoke test. FAKE demo pod only."""
import shutil
from pathlib import Path

import dashboard
import pie
import smoke

TOOLS = Path(__file__).resolve().parent.parent


def test_finds_odd_text_and_empty_tabs():
    page = ('<section class="page" id="a">ok</section><section class="page" id="b">' + "x " * 40 + "Margin None% "
            "<script>var t='{ticker}'</script></section>")
    assert smoke.empty_tabs(page) == ["a"]
    odd = smoke.suspects("p", page)
    assert [o["what"] for o in odd] == ["an empty value printed as None"]
    assert smoke.suspects("p", "<p>Chat · 1 messages</p>")[0]["what"] == "'1 messages'"


def test_runs_on_a_copy_and_reports_a_crash(tmp_path, monkeypatch):
    p = dashboard.demo_pod(tmp_path)
    shutil.copytree(TOOLS / "templates", p / "templates", dirs_exist_ok=True)
    before = sorted(x.relative_to(p).as_posix() for x in p.rglob("*"))

    def boom(*a, **k):
        raise ValueError("FAKE failure")
    monkeypatch.setattr(pie, "html_block", boom)
    r, md = smoke.run(p, say=lambda s: None)
    assert any("FAKE failure" in c["error"] for c in r.crashed) and "## Crashed" in md
    after = sorted(x.relative_to(p).as_posix() for x in p.rglob("*") if not x.relative_to(p).as_posix().startswith("runs"))
    assert after == [b for b in before if not b.startswith("runs")]       # the real pod is untouched
    assert list((p / "runs" / "smoke").glob("*.md"))
    import socket
    assert socket.create_connection is smoke._REAL[1]                   # network is given back
