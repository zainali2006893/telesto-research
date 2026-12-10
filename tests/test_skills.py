"""Every agent skill file is well formed, marked v0, gated, checked, and free of trade talk."""
import re

import check_agent_output as cao
from conftest import POD

SKILLS = POD / "skills"
AGENTS = {"a0": "A0", "a1": "A1", "a2": "A2", "a3": "A3", "a4": "A4",
          "a5": "A5", "a6": "A6", "a7": "A7", "a8": "A8", "a9": "A9", "a10": "A10", "a11": "A11", "a12": "A12",
          "a13": "A13", "a14": "A14", "a15": "A15", "a16": "A16", "a17": "A17"}
SECTIONS = ["## Job", "## Guard", "## Inputs", "## Session start", "## Evaluation rules",
            "## Checklist", "## Commands", "## Worked example (FAKECO", "## Mistakes we've made"]


def skill_files():
    return sorted(SKILLS.glob("*/SKILL.md"))


def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "no frontmatter"
    return dict(re.findall(r'^([a-z-]+):\s*"?(.*?)"?\s*$', m.group(1), re.M))


def test_every_agent_has_a_skill():
    prefixes = {p.parent.name.split("-")[0] for p in skill_files()}
    assert prefixes == set(AGENTS)


def test_each_skill_is_well_formed():
    for p in skill_files():
        text = p.read_text()
        fm = frontmatter(text)
        assert fm["name"] == p.parent.name, p
        assert 0 < len(fm["description"]) <= 1024 and "<" not in fm["description"], p
        assert fm.get("disable-model-invocation") == "true", p
        assert "v0 draft" in text, p
        for s in SECTIONS:
            assert s in text, f"{p}: missing {s}"
        agent = AGENTS[p.parent.name.split("-")[0]]
        assert f"tools/agent_inputs.py {agent}" in text, p
        assert f"tools/check_agent_output.py {agent}" in text, p
        mistakes = text.split("## Mistakes we've made")[1]
        assert not re.sub(r"(?s)<!--.*?-->", "", mistakes).strip(), f"{p}: mistakes section should start empty"


def test_no_trade_talk_in_skills():
    for p in list(skill_files()) + list(SKILLS.glob("*/personas/*.md")) + [SKILLS / "README.md"]:
        assert cao.trade_talk(p.read_text()) == [], p


def test_bear_panel_has_five_personas():
    personas = sorted((SKILLS / "a6-bear-panel" / "personas").glob("*.md"))
    assert len(personas) == cao.PERSONAS


def test_skills_hold_no_company_or_sector_assumptions():
    """Company facts live in names/, sector knowledge in sectors/. Skills stay generic (worked examples are FAKE)."""
    banned = ["Anthropic", "OpenAI", "Cerebras", "NBIS", "ANT short", "CBRS long", "AI capex", "AI compute spending"]
    for p in list(skill_files()) + list(SKILLS.glob("*/personas/*.md")):
        body = p.read_text().split("## Worked example")[0]
        for word in banned:
            assert word not in body, f"{p}: '{word}' belongs in a sector pack or a name folder"
