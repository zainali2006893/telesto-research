"""Sources as links on the words themselves (tools/source_links.py). FAKE data only."""
import source_links as sl


def test_number_becomes_the_link_and_the_path_disappears():
    h = sl.linkify("<p>FAKE revenue was $1,034.2m [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt], up 3x [calc].</p>")
    assert ">$1,034.2m</span>, up 3x [calc]" in h
    assert 'data-ref="2026-11-04/FAKECO_SEC_10Q_2026Q3.txt"' in h and "[src:" not in h
    assert 'data-near="FAKE revenue was $1,034.2m"' in h and "10-Q 2026Q3" in h


def test_quote_and_bracketed_sentence_and_bare_raw_path():
    h = sl.linkify("FAKE said &quot;compute is subject to allocation&quot; [src: raw/2026-12-06/F.htm]")
    assert "&quot;<span class=\"srclink srctext\"" in h and ">compute is subject to allocation</span>&quot;" in h
    h = sl.linkify("FAKECO links to GPU (reported: We buy GPUs from one FAKE supplier.) "
                   "[names/FAKECO/raw/2026-11-04/FAKECO_SEC_10Q_2026Q3.txt].")
    assert "(reported: <span" in h and ">We buy GPUs from one FAKE supplier.</span>)." in h and "names/FAKECO/raw" not in h.split("data-ref")[0]


def test_plain_words_link_only_the_last_few_and_second_source_is_small():
    h = sl.linkify("<li>FAKE gross margin fell because of one-off compute costs this year [src: a.txt] [src: b.txt]</li>")
    assert "FAKE gross margin fell because <span" in h and ">of one-off compute costs this year</span>" in h
    assert h.count("srctext") == 1 and "srcmore" in h and 'data-ref="b.txt"' in h


def test_chips_from_dashboard_become_links_and_protected_text_is_untouched():
    import dashboard
    h = sl.linkify(dashboard.inline("FAKE revenue $5.0 billion [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]", True))
    assert ">$5.0 billion</span>" in h and "tag-src" not in h and "[10-Q" not in h
    keep = "<textarea>FAKE $5 [src: a.txt]</textarea><pre>[src: b.txt]</pre>"
    assert sl.linkify(keep) == keep
    attr = '<a title="FAKE [names/FAKECO/raw/2026-11-04/x.txt]">x</a>'
    assert sl.linkify(attr) == attr


def test_json_only_html_keys():
    out = sl.linkify_json({"html": "FAKE 5% [src: a.txt]", "text": "FAKE 5% [src: a.txt]", "items": [{"card_html": "x 1 [src: a.txt]"}]})
    assert "srctext" in out["html"] and out["text"] == "FAKE 5% [src: a.txt]" and "srctext" in out["items"][0]["card_html"]


def test_ledger_quote_finds_the_sentence_behind_a_number(tmp_path):
    import sqlite3
    import source_view
    raw = tmp_path / "names" / "FAKECO" / "raw" / "2026-11-04"
    raw.mkdir(parents=True)
    (raw / "FAKECO_SEC_10Q_2026Q3.txt").write_text("FAKE\nWe had 212 stores.\nNet sales were $1,034.2 million in the quarter.\n")
    db = tmp_path / "data" / "facts"
    db.mkdir(parents=True)
    con = sqlite3.connect(str(db / "ledger.db"))
    con.execute("CREATE TABLE facts (quote TEXT, value TEXT, source TEXT, status TEXT)")
    con.execute("INSERT INTO facts VALUES ('Net sales were $1,034.2 million in the quarter', '1034.2', "
                "'2026-11-04/FAKECO_SEC_10Q_2026Q3.txt', 'checked')")
    con.commit()
    con.close()
    r = source_view.view(tmp_path, "FAKECO", "2026-11-04/FAKECO_SEC_10Q_2026Q3.txt", "Sales came to $1,034.2m")
    assert r["found"] and "quoted words, line 3" in r["where"] and "srcline" in r["html"]


def test_a_cell_that_is_only_a_path_shows_a_short_label():
    h = sl.linkify("<td>FAKE quote</td><td>2026-11-04/FAKECO_SEC_10Q_2026Q3.txt</td>")
    assert ">10-Q 2026Q3</span></td>" in h and 'data-ref="2026-11-04/FAKECO_SEC_10Q_2026Q3.txt"' in h
