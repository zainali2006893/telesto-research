"""Earnings card and guidance tests, on FAKE data only."""
import earnings
from conftest import EXAMPLE

CARD = EXAMPLE / "earnings_cards" / "2026Q4.md"


def test_card_scores_against_print_day_numbers():
    text = earnings.score_card(CARD)
    assert "| live capacity MW | 190 | >= 200 | 205 | beat (+7.9%) | MET |" in text
    assert "| gross margin | 37 | >= 36 | 34 | miss (-8.1%) | NOT MET |" in text
    assert "no data" in text and "1 of 2 of your lines met" in text


def test_old_quarter_numbers_do_not_count(tmp_path):
    m = tmp_path / "metrics.csv"
    m.write_text("date,metric,value,source\n2026-11-04,gross margin,38.4%,FAKE\n")
    text = earnings.score_card(CARD, metrics_csv=m)
    assert "0 of 0 of your lines met" in text


def test_lower_is_better_line(tmp_path):
    card = tmp_path / "c.md"
    card.write_text("| Field | Value |\n|---|---|\n| Print date | 2027-01-10 |\n\n"
                    "| Line | Market expects | I need to see | Comparison |\n|---|---|---|---|\n| capex $m | 500 | 450 | <= |\n")
    m = tmp_path / "metrics.csv"
    m.write_text("date,metric,value,source\n2027-01-10,capex $m,440,FAKE\n")
    assert "beat (-12.0%) | MET |" in earnings.score_card(card, metrics_csv=m)


def test_card_without_print_date(tmp_path):
    card = tmp_path / "c.md"
    card.write_text("| Field | Value |\n|---|---|\n| Print date | |\n")
    assert "fill in 'Print date'" in earnings.score_card(card)


def test_guidance_accuracy():
    text = earnings.guidance(EXAMPLE / "guidance_FAKE.csv")
    assert "| 2026Q2 | revenue $m | 380 to 400 | 412.6 | above | +5.8% |" in text
    assert "| 2026Q3 | gross margin | 40 | 38.4 | below | -4.0% |" in text
    assert "| revenue $m | 3 | 0 | 1 | 2 | +5.9% |" in text
    assert "pending" in text
