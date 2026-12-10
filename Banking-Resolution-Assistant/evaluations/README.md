# Evaluation Repository

- `dataset.jsonl`: grounded-answer regression cases including supported and unsupported questions.
- `evaluate_grounded_api.py`: calls the existing Sprint 2 `/answers/grounded` endpoint and checks whether supported cases include citations and unsupported cases abstain.
- `results.json`: generated output (not committed by default).

Run with the API available:

```powershell
python evaluations/evaluate_grounded_api.py
```

This evaluator covers the grounded RAG API. The agent workflow is additionally checked through the Sprint 3 unit tests and the manual approval/resume demonstration in `docs/sprint3/README.md`.

The local Ollama model defaults to a maximum of 1024 generated tokens per
response. Set `OLLAMA_NUM_PREDICT` in the process environment or the
agent configuration to adjust it; a smaller limit can truncate a response.

## Agent workflow artifacts

Run `python -m app.observability.export_evaluation` from the project root after
the app has generated event and span logs. It produces `logs.jsonl` and
`agent_trace.json` from actual local records with field allowlists, plus
`tools_catalogue.json` and `mcp_tool_schema.json` from the registered MCP
tools. The generated files are snapshots; rerun the command after a workflow.
`SPRINT3_EVENT_LOG` and `SPRINT3_TRACE_LOG` can select other source files.
Review the output before sharing. Trace spans do not contain cost measurements.
The supplied snapshots were generated from a synthetic complaint and a
substituted policy-retrieval service; they do not prove live RAG retrieval.

`tools_error_matrix.csv` documents the requested controls and their current
implementation status. Rows marked not implemented are not enforced.
The LangGraph workflow uses fixed evidence retrieval and state-bound writes.
The LangChain Investigator selects a bounded review-priority tool, and the
LangChain Resolver calls a tool that saves the code-generated evidence-only
draft. Code assembles attributed evidence and the deterministic Guard report.
The Guard checks the draft template and blocks proposed amounts; it does not
verify transaction records or policy applicability. Human review remains necessary.

The workflow persists new checkpoints to `app/workflow_checkpoints.sqlite`.
Existing in-memory checkpoints do not migrate. The runner tracks discovered
complaints in `guard_jobs` and prints each thread ID for human resume.
Previously reviewed complaints are marked `legacy_reviewed` rather than
automatically reprocessed. Failed, legacy retry, and interrupted `running` jobs
need manual reconciliation; retrying after an uncertain tool write can duplicate
side effects. The headers used for role selection are not authentication and
this application should not be exposed as a production banking service.

Guard reviews and reports are scoped to a saved draft, not just a complaint.
The database migration preserves older records without a draft ID, but they
cannot be reliably assigned to a draft and are excluded from new scoped reports.
Existing reports are not rewritten. Direct MCP callers must supply the matching
`draft_id` for Guard review and report tools. Restart the API to load these
changes; old checkpoints retain their reports but cannot resume under the new
evidence-only review rules.

The workflow supplies the complaint ID and retrieved policy evidence to draft
creation. Proposed amounts are blocked before draft creation. Existing traces
can contain tool inputs, so review them carefully before sharing.
