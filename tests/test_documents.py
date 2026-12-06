"""Documents tab and the document helper's drafts (tools/documents.py, A12 check). FAKE data only."""
import check_agent_output as cao
import documents
import pod_app
from test_pod_app import pod  # noqa: F401

DRAFT = """For: desk/supply_chain_map.md
Request: map the FAKE layers first

## Draft
### Layer: chips
- FAKECHIP: makes the FAKE accelerator [src: FAKECO_SEC_10Q_2026Q3.txt]
  Why it matters: [your view]

## Open questions for Zain
Reasoning:
1. FAKE one.
2. FAKE two.
3. FAKE three; weakest link FAKE.
"""


def test_doc_draft_check():
    assert cao.check_doc_draft(DRAFT) == []
    assert any("uncited" in p for p in cao.check_doc_draft(DRAFT.replace(" [src: FAKECO_SEC_10Q_2026Q3.txt]", "")))
    assert any("For:" in p for p in cao.check_doc_draft(DRAFT.replace("desk/supply_chain_map.md", "thesis.md")))


def test_drafts_show_under_their_document_and_never_touch_it(pod):  # noqa: F811
    (pod / "desk" / "supply_chain_map.md").write_text("# My FAKE map\n\nFAKE words of mine.\n")
    before = (pod / "desk" / "supply_chain_map.md").read_text()
    d = documents.drafts_dir(pod)
    d.mkdir(parents=True)
    (d / "2026-12-06.md").write_text(DRAFT)
    html = documents.render(pod, have=True)
    assert "Supply-chain map" in html and "AI draft: map the FAKE layers first" in html and "My FAKE map" in html
    assert "Use it (opens your editor)" in html and "Ask AI to add something" in html
    assert documents.draft_body(pod, "2026-12-06.md").startswith("### Layer: chips")
    assert documents.draft_body(pod, "../worldview.md") == ""
    assert documents.set_aside(pod, "2026-12-06.md")["ok"] and documents.pending(pod) == []
    assert (pod / "desk" / "supply_chain_map.md").read_text() == before


def test_doc_ask_refuses_other_files(pod):  # noqa: F811
    assert not pod_app.doc_ask(pod, "names/FAKECO/thesis.md", "x")["ok"]
    assert not pod_app.doc_ask(pod, "desk/worldview.md", "")["ok"]
    page = pod_app.page(pod)
    assert ">Documents<" in page and "Desk tools" in page
