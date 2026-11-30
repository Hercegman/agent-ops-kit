import pytest

from agent_ops_kit.policy import Allow, Deny, WriteNote, decide
from agent_ops_kit.service import AokError, PolicyDenied
from agent_ops_kit.vault.store import VaultError

NOTE = {
    "project": "Warehouse",
    "title": "Stock sync lock again",
    "problem": "Sync stopped after a stale lock on wh-app-1.",
    "fix": "Removed the lock.",
    "verification": "Three cron runs succeeded.",
}


def test_projects_and_hub(vault):
    assert vault.projects() == ["Office-IT", "Warehouse", "Webshop"]
    hub = vault.hub("Warehouse")
    assert hub.is_hub and hub.meta["tracker_project"] == "OPS"
    assert "2026-11-19 - Stock sync drift" in hub.links


def test_case_notes_newest_first(vault):
    notes = vault.case_notes("Warehouse")
    assert [note.meta["ticket"] for note in notes] == ["OPS-103", "OPS-98"]


def test_search_needs_every_word_and_ranks_title_hits(vault):
    hits = vault.search("backup")
    assert hits[0].path == "Office-IT/2026-11-08 - Backup job failed on office-nas-1.md"
    assert vault.search("backup printer") == []
    assert [hit.project for hit in vault.search("lock", project="Warehouse")] == ["Warehouse"]
    assert vault.search("  ") == []


def test_read_rejects_paths_outside_the_vault(vault):
    assert vault.read("Home.md").title == "Kestrel Cycles: operations vault"
    for path in ("../policy.yaml", "/etc/passwd", "Webshop/missing.md"):
        with pytest.raises(VaultError):
            vault.read(path)


@pytest.mark.parametrize(
    ("path", "text", "rule"),
    [
        ("Webshop/2026-11-30 - ok.md", "fine", None),
        ("Daily/2026-11-30.md", "fine", None),
        ("Home.md", "fine", "vault.path"),
        ("Webshop/../../etc/x.md", "fine", "vault.path"),
        ("Webshop/.hidden.md", "fine", "vault.path"),
        ("Webshop/a/b.md", "fine", "vault.path"),
        ("Webshop/note.txt", "fine", "vault.path"),
        ("Webshop/ok.md", "host 192.168.1.20 is down", "vault.forbidden_patterns"),
        ("Webshop/ok.md", f"a {chr(0x2013)} b", "text.forbid_chars"),
    ],
)
def test_write_note_policy(policy, path, text, rule):
    decision = decide(policy, WriteNote(path, text))
    if rule is None:
        assert isinstance(decision, Allow)
    else:
        assert isinstance(decision, Deny) and decision.rule == rule


def test_write_note_denied_outside_writable_dirs(policy):
    policy.vault.writable_dirs = ["Daily/"]
    assert decide(policy, WriteNote("Webshop/ok.md", "fine")).rule == "vault.writable_dirs"


def test_case_note_is_written_and_linked_once(service, vault):
    path = service.vault_case_note(**NOTE, ticket="OPS-103", tags=["sync"])
    note = vault.read(path)
    assert note.meta == {
        "project": "Warehouse",
        "date": note.meta["date"],
        "tags": ["sync"],
        "ticket": "OPS-103",
    }
    assert "## Problem" in note.body and "## Verification" in note.body
    hub_text = (vault.root / "Warehouse" / "Warehouse.md").read_text()
    assert hub_text.count("[[2026-11-30 - Stock sync lock again]]") == 1
    assert hub_text.rstrip().endswith("- [[2026-11-30 - Stock sync lock again]]")

    with pytest.raises(AokError) as exc:
        service.vault_case_note(**NOTE)
    assert exc.value.code == "note_exists"


def test_case_note_link_lands_inside_cases_section(service, vault):
    hub_file = vault.root / "Warehouse" / "Warehouse.md"
    hub_file.write_text(hub_file.read_text() + "\n## Later section\n\nText.\n")
    service.vault_case_note(**NOTE)
    text = hub_file.read_text()
    assert text.index("Stock sync lock again") < text.index("## Later section")


def test_case_note_validation(service, vault):
    with pytest.raises(AokError) as exc:
        service.vault_case_note(**{**NOTE, "fix": " "})
    assert exc.value.code == "note_format"
    with pytest.raises(AokError) as exc:
        service.vault_case_note(**{**NOTE, "project": "Nope"})
    assert exc.value.code == "unknown_project"
    with pytest.raises(PolicyDenied) as exc:
        service.vault_case_note(**{**NOTE, "title": "a/b"})
    assert exc.value.code == "vault.path"
    assert len(vault.case_notes("Warehouse")) == 2
