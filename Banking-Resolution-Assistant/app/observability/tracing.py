from __future__ import annotations
import os
import json
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager

from opentelemetry import trace
from langchain_core.callbacks import BaseCallbackHandler
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SpanExporter, SpanExportResult

_configured = False


class JsonlSpanExporter(SpanExporter):
    """Persist OpenTelemetry spans as newline-delimited JSON records."""

    def __init__(self):
        self.path = Path(os.getenv("SPRINT3_TRACE_LOG", "logs/otel_spans.jsonl"))
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def export(self, spans):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                for span in spans:
                    context = span.context
                    parent = span.parent
                    record = {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "name": span.name,
                        "trace_id": format(context.trace_id, "032x") if context else None,
                        "span_id": format(context.span_id, "016x") if context else None,
                        "parent_span_id": (
                            format(parent.span_id, "016x") if parent else None
                        ),
                        "start_time_unix_nano": span.start_time,
                        "end_time_unix_nano": span.end_time,
                        "attributes": dict(span.attributes or {}),
                        "status": str(span.status.status_code) if span.status else None,
                    }
                    handle.write(json.dumps(record, default=str) + "\n")
            return SpanExportResult.SUCCESS
        except Exception:
            return SpanExportResult.FAILURE

    def shutdown(self):
        return None


def configure_tracing() -> None:
    global _configured
    if _configured:
        return
    provider = TracerProvider(
        resource=Resource.create({"service.name": "banking-complaint-resolution-assistant"})
    )
    provider.add_span_processor(BatchSpanProcessor(JsonlSpanExporter()))
    if os.getenv("OTEL_CONSOLE_EXPORT", "false").lower() == "true":
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    _configured = True


def get_tracer():
    configure_tracing()
    return trace.get_tracer("banking-complaint-resolution-assistant")


class OpenTelemetryCallbackHandler(BaseCallbackHandler):
    """LangChain callback handler that creates spans for each model/tool run."""

    def __init__(self):
        self._spans = {}
        self._tracer = get_tracer()

    def _start(self, run_id, name, attributes=None):
        key = str(run_id)
        span = self._tracer.start_span(name)
        for attr, value in (attributes or {}).items():
            if value is not None:
                span.set_attribute(attr, str(value)[:500])
        self._spans[key] = span

    def _end(self, run_id, error=None):
        span = self._spans.pop(str(run_id), None)
        if span is not None:
            if error is not None:
                from opentelemetry.trace import Status, StatusCode
                span.set_status(Status(StatusCode.ERROR, str(error)[:500]))
            span.end()

    def on_llm_start(self, serialized, prompts, *, run_id, **kwargs):
        raw_id = (serialized or {}).get("id") or ["llm"]
        name = (serialized or {}).get("name") or (
            raw_id[-1] if isinstance(raw_id, (list, tuple)) else raw_id
        )
        self._start(run_id, "llm.call", {"llm.name": name, "llm.prompt_count": len(prompts)})

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        name = (serialized or {}).get("name") or "chat_model"
        self._start(run_id, "llm.chat_model.call", {
            "llm.name": name, "llm.message_count": len(messages)
        })

    def on_llm_end(self, response, *, run_id, **kwargs):
        self._end(run_id)

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._end(run_id, error)

    def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):
        name = (serialized or {}).get("name") or "tool"
        self._start(run_id, "langchain.tool.call", {
            "tool.name": name, "tool.input": input_str
        })

    def on_tool_end(self, output, *, run_id, **kwargs):
        self._end(run_id)

    def on_tool_error(self, error, *, run_id, **kwargs):
        self._end(run_id, error)
