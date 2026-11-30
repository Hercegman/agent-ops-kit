"""OpenTelemetry setup.

A span is one timed operation in a trace. The Service opens a span per tool
call and the Jira adapter one per HTTP request, so a trace shows where the
time of an agent action went. Without setup the OpenTelemetry API is a
no-op, so tracing costs nothing when it is off.
"""

from __future__ import annotations

import sys

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter


def setup_tracing(mode: str) -> None:
    """mode: off, console (spans to stderr) or otlp (OTEL_EXPORTER_OTLP_ENDPOINT)."""
    if mode == "off":
        return
    provider = TracerProvider(resource=Resource.create({"service.name": "agent-ops-kit"}))
    if mode == "console":
        # stderr, never stdout: on the stdio transport stdout is the MCP protocol.
        exporter = ConsoleSpanExporter(out=sys.stderr)
    else:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exporter = OTLPSpanExporter()
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
