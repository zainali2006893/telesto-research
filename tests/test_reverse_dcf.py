"""Reverse DCF tests, on FAKE numbers only."""
import pytest

import reverse_dcf as rd


def fake(**kw):
    base = dict(price=50, shares=300, net_debt=-2000, revenue=1500,
                margin_now=0.05, margin_target=0.25, years=5, discount=0.10, terminal_growth=0.03)
    base.update(kw)
    return rd.Inputs(**base)


def test_round_trip_recovers_growth():
    # Build a value from a known growth rate, set the price to match, and solve back.
    inp = fake()
    ev = rd.dcf_value(inp, 0.30)["ev"]
    inp.price = (ev - inp.net_debt) / inp.shares
    assert rd.implied_growth(inp) == pytest.approx(0.30, abs=1e-6)


def test_hand_calculation_one_year():
    # 1 year, flat margin 10%, revenue 100 -> growth g. FCF = 100(1+g)*0.1
    # EV = FCF/1.1 + FCF*1.02/(0.08)/1.1. Solve EV = 150 by hand: FCF = 150*1.1/(1+12.75) = 12.0
    inp = rd.Inputs(price=150, shares=1, net_debt=0, revenue=100, margin_now=0.1, margin_target=0.1,
                    years=1, discount=0.10, terminal_growth=0.02)
    assert rd.implied_growth(inp) == pytest.approx(12.0 / 10 - 1, abs=1e-6)


def test_higher_price_needs_more_growth():
    assert rd.implied_growth(fake(price=80)) > rd.implied_growth(fake(price=50))


def test_higher_discount_needs_more_growth():
    assert rd.implied_growth(fake(discount=0.12)) > rd.implied_growth(fake(discount=0.10))


def test_bad_inputs():
    with pytest.raises(ValueError):
        rd.dcf_value(fake(discount=0.03, terminal_growth=0.03), 0.1)
    with pytest.raises(ValueError):
        rd.implied_growth(fake(margin_target=0))


def test_cli_and_config(tmp_path, capsys):
    cfg = tmp_path / "fake.json"
    cfg.write_text('{"_note": "FAKE", "price": 50, "shares": 300, "net_debt": -2000, "revenue": 1500,'
                   ' "margin_now": 0.05, "margin_target": 0.25, "base_year": 2026}')
    assert rd.main(["--config", str(cfg), "--your-growth", "0.4"]) == 0
    out = capsys.readouterr().out
    assert "Today's price assumes revenue grows" in out and "2031" in out and "YOUR growth" in out
