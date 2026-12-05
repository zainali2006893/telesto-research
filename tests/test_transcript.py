"""Transcript tool tests, on FAKE transcripts only."""
import csv

import transcript as tr
from conftest import EXAMPLE
from rawtext import read_text

Q2 = EXAMPLE / "raw" / "2026-08-05" / "FAKECO_TRANSCRIPT_2026Q2.txt"
Q3 = EXAMPLE / "raw" / "2026-11-04" / "FAKECO_TRANSCRIPT_2026Q3.txt"


def test_block_format_split():
    turns = tr.split(read_text(Q2))
    who = [(t.section, t.speaker, t.kind) for t in turns]
    assert who[0] == ("prepared", "Operator", "operator")
    assert ("prepared", "Jane Example", "remarks") in who
    assert ("qa", "Alex Analyst", "question") in who
    assert ("qa", "Pat Probe", "question") in who
    assert ("qa", "Sam Sample", "answer") in who
    jane = next(t for t in turns if t.speaker == "Jane Example")
    assert jane.role == "Chief Executive Officer" and jane.text.startswith("Thank you.")
    # participants list and cover page are not turns
    assert not any("FAKE SAMPLE" in t.text for t in turns)


def test_inline_format_split():
    turns = tr.split(read_text(Q3))
    assert [(t.section, t.kind) for t in turns] == [("prepared", "remarks"), ("qa", "question"), ("qa", "answer")]
    assert turns[0].speaker == "Jane Example" and turns[0].role == "CEO"


def test_dash_format_and_unknown_management_in_qa():
    text = ("Presentation\nJohn Doe -- Chief Executive Officer\nWelcome to the FAKE call.\n"
            "Questions and Answers\nAnn Ask -- Fakebank Securities -- Analyst\nWhat about margins?\n"
            "Rita Reply -- Vice President, Finance\nThey are fine.\n")
    turns = tr.split(text)
    assert [(t.speaker, t.kind) for t in turns] == [("John Doe", "remarks"), ("Ann Ask", "question"),
                                                    ("Rita Reply", "answer")]


def test_csv_output(tmp_path):
    out = tmp_path / "turns.csv"
    assert tr.main(["split", str(Q2), "--out", str(out)]) == 0
    rows = list(csv.DictReader(open(out)))
    assert rows[0]["section"] == "prepared" and {"speaker", "role", "kind", "words", "text"} <= set(rows[0])


def test_compare_terms_and_phrases():
    report = tr.compare([("Q2", tr.spoken(read_text(Q2))), ("Q3", tr.spoken(read_text(Q3)))],
                        ["backlog", "fast inference", "gross margin"], min_count=2)
    assert "| backlog | 1 | 0 | VANISHED |" in report
    assert "| fast inference | 0 | 1 | NEW |" in report
    assert "margin guidance (3)" in report
    # speaker names are not counted as phrases
    assert "sam sample" not in report


def test_term_count_whole_words():
    assert tr.term_count("ARR grew; arrow; ARR.", "ARR") == 2
