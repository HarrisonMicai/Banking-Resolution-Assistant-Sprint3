# Sprint 3 — Complaint Resolution Assistant

Sprint 3 adds a multi-agent workflow around the existing Sprint 2 FastAPI and RAG application. The existing `app/rag/` code and ChromaDB collection remain in place.

## Architecture

- **FastAPI**: existing application entry point and Sprint 2 API routes.
- **LangGraph**: predefined sequence with checkpointed human interruptions and LangChain Investigator and Resolver agents inside their respective stages.
- **Investigator**: code retrieves the complaint, account, transaction evidence and policy excerpts; the Ollama agent inspects a summary via a tool, then calls one of two tools to select a bounded review priority.
- **Investigation output**: code formats the retrieved records, policy sources, evidence limitations and selected priority into a detailed human-readable report. The model does not generate factual claims or determine policy applicability.
- **Resolver and Guard**: the Ollama Resolver calls a state-bound tool to save a code-generated evidence-only draft. Code checks it against the saved template. The Guard does not determine the truth of records or policy applicability.
- **FastMCP**: three Streamable HTTP servers mounted under `/mcp/operational`, `/mcp/policy`, and `/mcp/resolution`.
- **Local LLM**: Qwen3.5:4B through Ollama by default. The workflow requires `LLM_PROVIDER=ollama`. RAG policy embeddings remain Gemini and are configured separately.
- **Human approval**: Analyst review always pauses the graph. Escalated cases pause again for Supervisor review.
- **Observability**: OpenTelemetry spans around graph/model/tool/human steps plus append-only JSONL event logs.

## Workflow

1. `investigator_agent`
2. `resolution_agent`
3. `guard_agent`
4. `report_guard_agent`
5. `initial_human_review`
6. `escalate_draft`, `supervisor_review`, and `apply_supervisor_decision`

Guard failures cause the workflow to abstain and require manual intervention;
it does not open human approval. Proposed financial amounts are blocked before
draft creation because manually entered evidence is not verified. Analyst review accepts only
`escalate`. A Supervisor may `approve` or `reject` the draft. This does not
issue a refund, fee reversal, account adjustment, customer message, or case closure.

## FastMCP servers

| Server | Tools | Agent access |
|---|---|---|
| Operational | `get_complaint_case`, `get_customer_account_facts` | Investigator (read-only) |
| Policy | `search_approved_policies` | Investigator (approved Public/Internal retrieval) |
| Resolution | `create_resolution_draft`, `record_escalation`, `record_human_decision` | Resolver gets draft creation; graph nodes call decision tools |

Code retrieves evidence in predefined steps. The Investigator agent inspects
the evidence summary and chooses one of two priority tools. The Resolver calls a draft tool whose
arguments and contents are fixed by workflow state. Agents cannot select
arbitrary MCP calls or alter the saved recommendation. Missing agent tool
calls fail explicitly. Human decision tools are called only after an API
review request passes role and decision validation.
MCP endpoints use stateless JSON responses. Policy search sends a fixed
category-based query to the existing Gemini embedding service, not the complaint
description. The workflow does not embed resolution drafts.
Each FastAPI lifespan starts fresh MCP session managers and closes them on
shutdown, so repeated application startups in the same process are supported.

Transient network errors and timeouts, plus explicit HTTP 429 and server-error
exceptions, on read-only tool calls and individual Ollama model calls are retried up to three
total attempts with 1- and 2-second delays and no jitter. Recognized MCP
timeout and connection errors are also retried for reads. Write calls are not automatically retried;
inspect the state before any manual retry. A failed runner job requires manual
reconciliation. New workflow starts need a fresh thread ID.

## Setup (Windows PowerShell)

Run from the repository root.

```powershell
# Create/activate a virtual environment if needed
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install all Sprint 2 + Sprint 3 dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# Configure the existing RAG Gemini embedding key
Copy-Item app\rag\.env.example app\rag\.env
# Edit app\rag\.env and set GOOGLE_API_KEY

# Configure agent model
Copy-Item .env.example .env
# Defaults to Ollama Qwen3.5:4B
```

Start and verify Ollama in another terminal:

```powershell
ollama pull qwen3.5:4b
ollama run qwen3.5:4b
```

Start the API and mounted MCP servers:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000/docs`. MCP endpoints are mounted at:

- `http://127.0.0.1:8000/mcp/operational/mcp/`
- `http://127.0.0.1:8000/mcp/policy/mcp/`
- `http://127.0.0.1:8000/mcp/resolution/mcp/`

## Enter transaction evidence

The local transaction store starts empty. After restarting the API, enter only
records obtained from a real source; do not invent history. An entry belongs to
one account and its source reference must be unique for that account.

```powershell
$headers = @{ "X-Actor-ID" = "analyst-demo"; "X-Actor-Role" = "analyst" }
$accountId = Read-Host "Account ID"
$entry = @{
  source_reference = Read-Host "Unique source reference"
  transaction_date = Read-Host "Transaction date (YYYY-MM-DD)"
  amount = Read-Host "Nonnegative amount (e.g. 12.50)"
  currency = Read-Host "Three-letter uppercase currency code"
  direction = Read-Host "Direction (debit or credit)"
  kind = Read-Host "Kind (fee or transaction)"
  description = Read-Host "Description from the source"
} | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/accounts/$accountId/transaction-evidence" `
  -Headers $headers -ContentType "application/json" -Body $entry |
  ConvertTo-Json -Depth 10
```

Records are user-entered, not bank-verified, and history is always incomplete.
An empty store means history is unavailable, not that no transaction occurred.
Independent verification and policy review are required; the balance is not
proof that a fee was or was not charged.

## Demo workflow

The ZIP contains a sample SQLite database with complaint ID `1` in the repository-root `customer.db`. Confirm it is the database used by the existing `app/database/connection.py` before demoing.

Start investigation (analyst role):

```powershell
$headers = @{
  "X-Actor-ID" = "analyst-demo"
  "X-Actor-Role" = "analyst"
}
$body = @{ complaint_id = 1 } | ConvertTo-Json
$run = Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/agent/workflows" `
  -Headers $headers -ContentType "application/json" -Body $body
$run | ConvertTo-Json -Depth 12
$thread = $run.thread_id
```

The response should include an `__interrupt__` review payload with the
evidence-only draft and investigation. Do not pass `proposed_amount`: the
current workflow abstains on any amount. Submit the appropriate decision:

```powershell
$review = @{
  decision = "escalate"
  rationale = "Reviewed the evidence and recommendation."
} | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/agent/workflows/$thread/resume" `
  -Headers $headers -ContentType "application/json" -Body $review |
  ConvertTo-Json -Depth 12
```

If the Analyst escalates, the response pauses at Supervisor review. Resume using a Supervisor identity.

```powershell
$supervisorHeaders = @{
  "X-Actor-ID" = "supervisor-demo"
  "X-Actor-Role" = "supervisor"
}
$supervisorReview = @{
  decision = "approve" # or "reject"
  rationale = "Supervisor reviewed the escalated recommendation."
} | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/agent/workflows/$thread/resume" `
  -Headers $supervisorHeaders -ContentType "application/json" `
  -Body $supervisorReview | ConvertTo-Json -Depth 12
```


### Python CLI

The CLI is a thin client for the same FastAPI workflow endpoints:

```powershell
python -m app.cli start --complaint-id 1 --actor-id analyst-demo --actor-role analyst
python -m app.cli resume --thread-id <THREAD_ID> --actor-id analyst-demo --actor-role analyst --decision escalate --rationale "Reviewed evidence"
```

The CLI also blocks a supplied `--proposed-amount` under the current evidence rules.

## Other checks

```powershell
# Existing Sprint 2 tests
python -m pytest app/tests -q

# Sprint 3 tests
python -m pytest app/tests/sprint3 -q

# Grounded RAG endpoint
$body = @{
  question = "What cases need immediate escalation?"
  user_access = "Internal"
  top_k = 5
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/answers/grounded" `
  -ContentType "application/json" -Body $body
```

JSONL events are written to `logs/sprint3_events.jsonl`; exported OpenTelemetry spans are written to `logs/otel_spans.jsonl`. Set `OTEL_CONSOLE_EXPORT=true` to also print spans to the console.

To follow workflow stages in a separate PowerShell terminal:

```powershell
Get-Content logs\sprint3_events.jsonl -Wait -Tail 20
```

Look for `workflow.stage_started`, `agent.investigator.policy_search_started`,
`agent.investigator.ollama_started`, and `workflow.stage_failed`. Model execution
and policy retrieval may take time.

## Security and demo boundary

This package provides a local development role-header gate for demonstrating Analyst/Supervisor separation. `X-Actor-ID` and `X-Actor-Role` are **not production authentication** and can be spoofed by a caller who can reach the local API. Keep the demo bound to localhost. In a deployed environment, replace the demo header identity with verified identity claims from the approved identity provider and enforce authorization at the API and MCP transport boundaries. Workflow checkpoints are persisted in SQLite.

## Known limitations to disclose

- The Sprint 3 SQLite draft/event store is a demonstration store separate from the Sprint 2 complaint database.
- The current graph records human review decisions on recommendation drafts; it does not execute financial actions or close complaints.
- The default agent policy tool exposes Public and Internal approved policy labels; Restricted policy evidence is not exposed to the agent tool loop.
- The RAG query embedding still requires the existing Gemini API key. Switching `LLM_PROVIDER` changes the agent chat model only.
- Policy retrieval uses a generic category query; a human must check relevance and applicability.
- Old checkpoints and drafts are preserved but cannot resume under the new evidence-only review rules; reconcile them manually and start a new workflow.
- All proposed financial amounts are currently blocked; there is no verified transaction source or amount-based approval path.
