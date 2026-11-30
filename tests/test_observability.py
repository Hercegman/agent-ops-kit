import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from typer.testing import CliRunner

from agent_ops_kit.audit import AuditLog, read_entries, render_summary, summarise
from agent_ops_kit.cli.main import app
from agent_ops_kit.service import PolicyDenied

exporter = InMemorySpanExporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(exporter))
trace.set_tracer_provider(provider)  # once per test process


@pytest.fixture
def spans():
    exporter.clear()
    return exporter


def test_one_span_per_service_call(service, draft, spans):
    service.create_ticket(service.propose_ticket(draft).token)
    with pytest.raises(PolicyDenied):
        service.propose_comment("CUST-EU-12", "hi")
    finished = {span.name: span.attributes for span in spans.get_finished_spans()}
    assert finished["aok.create_ticket"]["aok.status"] == "created"
    assert finished["aok.create_ticket"]["aok.result"] == "OPS-106"
    denied = finished["aok.propose_comment"]
    assert (denied["aok.decision"], denied["aok.rule"]) == ("deny", "tracker.deny_comment_projects")
    assert denied["aok.target"] == "CUST-EU-12"


def test_audit_summary(service, draft, tmp_path):
    service.audit = AuditLog(tmp_path / "audit.jsonl")
    service.create_ticket(service.propose_ticket(draft).token)
    for key in ("CUST-EU-12", "SHOP-12"):
        with pytest.raises(PolicyDenied):
            service.propose_comment(key, "hi")
    service.search_tickets(project="OPS")

    days = summarise(read_entries(tmp_path / "audit.jsonl"))
    day = days["2026-11-30"]
    assert (day["calls"], day["proposed"], day["written"], day["denied"]) == (5, 1, 1, 2)
    assert day["denied:tracker.deny_comment_projects"] == 1
    text = render_summary(days)
    assert "| 2026-11-30 | 5 | 1 | 1 | 2 | 0 | 0 |" in text
    assert "- 2026-11-30 denied tracker.comment_projects: 1" in text
    assert "- 2026-11-30 written create_ticket: 1" in text


def test_audit_report_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("AOK_AUDIT_FILE", str(tmp_path / "none.jsonl"))
    result = CliRunner().invoke(app, ["audit", "report"])
    assert result.exit_code == 0 and "no audit entries" in result.output
