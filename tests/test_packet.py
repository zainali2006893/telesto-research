"""Packet builder tests, on FAKE data only."""
import datetime as dt
import shutil

import pytest

import packet
from conftest import EXAMPLE, POD


@pytest.fixture
def name_dir(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "names" / "FAKECO")
    shutil.copytree(POD / "examples" / "prices", tmp_path / "data" / "prices")
    return tmp_path / "names" / "FAKECO"


def test_packet_builds_every_section(name_dir):
    out = packet.build(name_dir, as_of=dt.date(2026, 12, 5))
    text = out.read_text()
    for part in ("Status: **Watch**", "| fact_base | yes", "## Price and returns", "| gross margin | 41.3% | 38.4% |",
                 "## Guidance accuracy", "not reported yet", "## Earnings calls", "| backlog | 1 | 0 | VANISHED |",
                 "ADDED: We have entered into GPU-backed financing", "## Raw file inventory"):
        assert part in text, part
    assert (name_dir / "packet" / "risk_factor_diff.md").exists()
    assert len(list((name_dir / "packet" / "transcripts").glob("*.csv"))) == 2


def test_packet_is_point_in_time(name_dir):
    early = packet.build(name_dir, as_of=dt.date(2026, 12, 5)).read_text()
    assert "2027-02-25" not in early.split("## Reported numbers")[1].split("##")[0]
    late = packet.build(name_dir, as_of=dt.date(2027, 3, 1)).read_text()
    assert "| gross margin | 41.3% | 38.4% | 34.0% |" in late
    assert "MET" in late


def test_packet_on_an_empty_name(tmp_path):
    import new_name
    d = new_name.create("FAKE", names_dir=tmp_path / "names")
    text = packet.build(d).read_text()
    assert "No prices yet" in text and "No metrics.csv yet" in text
