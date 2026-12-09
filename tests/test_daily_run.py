"""Daily data run and the 'Data as of' line. FAKE data only."""
import datetime as dt

import daily_run


def test_due_once_a_day_after_six(tmp_path):
    early = dt.datetime(2026, 12, 9, 5, 30)
    late = dt.datetime(2026, 12, 9, 7, 0)
    assert not daily_run.due(tmp_path, early)
    assert daily_run.due(tmp_path, late)
    daily_run.mark_done(tmp_path, late)
    assert not daily_run.due(tmp_path, late)
    assert daily_run.due(tmp_path, late + dt.timedelta(days=1))


def test_run_carries_on_after_a_failed_step(tmp_path):
    (tmp_path / "tools").mkdir()
    for n in ("a.py", "b.py"):
        (tmp_path / "tools" / n).write_text("")
    calls = []

    def runner(argv, cwd):
        calls.append(argv[1])
        return (1, "boom\nFAKE error") if argv[1].endswith("a.py") else (0, "")

    steps = [("A", ["tools/a.py"], False), ("B", ["tools/b.py"], False), ("Gone", ["tools/zz.py"], False),
             ("Needs SEC", ["tools/b.py"], True)]
    st = daily_run.run(tmp_path, dt.datetime(2026, 12, 9, 7), steps, runner)
    assert calls == ["tools/a.py", "tools/b.py"]
    oks = [s["ok"] for s in st["steps"]]
    assert oks == [False, True, None, None]
    assert "FAKE error" in st["steps"][0]["note"]
    assert "SEC contact" in st["steps"][3]["note"]
    assert st["date"] == "2026-12-09"
    assert not (tmp_path / daily_run.LOCK).exists()
    assert not daily_run.due(tmp_path, dt.datetime(2026, 12, 9, 9))


def test_lock_stops_a_second_run(tmp_path):
    assert daily_run._take_lock(tmp_path)
    st = daily_run.run(tmp_path, dt.datetime(2026, 12, 9, 7), [], lambda a, c: (0, ""))
    assert st.get("skipped")
    daily_run._drop_lock(tmp_path)
    assert daily_run.run(tmp_path, dt.datetime(2026, 12, 9, 7), [], lambda a, c: (0, ""))["date"] == "2026-12-09"


def test_freshness_line_marks_old_sources(tmp_path):
    raw = tmp_path / "names" / "FAKECO" / "raw" / "2026-12-01"
    raw.mkdir(parents=True)
    prices = tmp_path / "data" / "prices"
    prices.mkdir(parents=True)
    (prices / "FAKECO.csv").write_text("date,close\n2026-12-07,1\n2026-12-08,2\n")
    h = daily_run.freshness_html(tmp_path, dt.date(2026, 12, 9))
    assert "Data as of" in h
    assert "Prices 8 Dec" in h and "Filings 1 Dec" in h
    assert "class='stale' title='8 day(s) old'>Filings" in h
    assert "Trackers none yet" in h
    assert "Prices: 2026-12-08 (1 days old)" in daily_run.status_text(tmp_path, dt.date(2026, 12, 9))


def test_failed_steps_are_counted_on_the_line(tmp_path):
    daily_run._save_state(tmp_path, {"date": "2026-12-09", "steps": [{"step": "X", "ok": False, "note": "FAKE"}]})
    assert "1 step(s) had a problem" in daily_run.freshness_html(tmp_path, dt.date(2026, 12, 9))
