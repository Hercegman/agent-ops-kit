from conftest import make_draft

from agent_ops_kit.core.models import project_of
from agent_ops_kit.core.render import render_adf, render_markdown


def test_project_of():
    assert project_of("OPS-12") == "OPS"
    assert project_of("CUST-EU-12") == "CUST-EU"


def test_markdown_has_prefix_sections_and_dod():
    text = render_markdown(make_draft())
    assert text.startswith("# OPS: Disk alert on shop-db-1\n")
    assert "## Context" in text
    assert "## Scope" in text
    assert "## Definition of done\n\n- Disk below 70 percent\n- Retention set to 7 days" in text


def test_adf_document_structure():
    doc = render_adf(make_draft(context="First paragraph.\n\nSecond paragraph."))
    assert doc["version"] == 1
    assert doc["type"] == "doc"
    kinds = [node["type"] for node in doc["content"]]
    assert kinds == [
        "heading", "paragraph", "paragraph", "heading", "paragraph", "heading", "bulletList",
    ]  # fmt: skip
    headings = [n["content"][0]["text"] for n in doc["content"] if n["type"] == "heading"]
    assert headings == ["Context", "Scope", "Definition of done"]
    items = doc["content"][-1]["content"]
    assert [item["content"][0]["content"][0]["text"] for item in items] == [
        "Disk below 70 percent",
        "Retention set to 7 days",
    ]
