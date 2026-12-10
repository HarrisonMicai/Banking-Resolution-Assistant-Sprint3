import json
from types import SimpleNamespace

from app.observability.export_evaluation import _records
from app.observability.tracing import JsonlSpanExporter


def test_span_exporter_writes_separate_json_lines(tmp_path):
    exporter = JsonlSpanExporter()
    exporter.path = tmp_path / "spans.jsonl"
    span = SimpleNamespace(
        name="agent.test", context=None, parent=None, start_time=1, end_time=2,
        attributes={}, status=None,
    )
    exporter.export([span, span])
    assert len([json.loads(line) for line in exporter.path.read_text().splitlines()]) == 2


def test_export_reads_legacy_literal_newline_separators(tmp_path):
    path = tmp_path / "legacy.jsonl"
    path.write_text('{"name":"first"}\\n{"name":"second"}\\n', encoding="utf-8")
    assert [record["name"] for record in _records(path)] == ["first", "second"]
