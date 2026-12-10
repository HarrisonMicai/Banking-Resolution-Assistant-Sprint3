from __future__ import annotations
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from opentelemetry import trace

LOG_PATH = Path(os.getenv("SPRINT3_EVENT_LOG", "logs/sprint3_events.jsonl"))
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
_logger = logging.getLogger("sprint3.events")


def log_event(event: str, **fields: Any) -> None:
    span = trace.get_current_span()
    span_context = span.get_span_context()
    trace_id = (
        format(span_context.trace_id, "032x")
        if span_context and span_context.is_valid else None
    )
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "trace_id": trace_id,
        **fields,
    }
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str) + "\n")
    _logger.info("%s", json.dumps(record, default=str))
