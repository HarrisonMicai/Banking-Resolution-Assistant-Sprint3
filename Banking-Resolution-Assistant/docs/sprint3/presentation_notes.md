# Sprint 3 Presentation — Speaker Notes and Code Walkthrough

## 1. Problem and objective
Sprint 2 established the complaint API and grounded RAG pipeline. Sprint 3 adds an agent workflow that can investigate a complaint, draft a recommendation, and route it through a human review process. The assistant remains advisory.

## 2. Architecture diagram
Walk left to right / top to bottom:
- FastAPI remains the application entry point.
- LangGraph owns the six workflow nodes and state.
- Investigator uses a LangChain `create_agent` loop with read-only operational and policy MCP tools.
- Policy MCP calls the existing Sprint 2 `RetrievalService`, which embeds the query with Gemini and searches the ChromaDB collection.
- Resolver uses a separate `create_agent` loop with only the draft-creation tool.
- The initial review is a LangGraph interrupt. A configured `SUPERVISOR_APPROVAL_THRESHOLD` routes amounts at/above the supplied threshold to a Supervisor; lower amounts go to an Analyst. Analyst escalation routes to the Supervisor checkpoint.
- OpenTelemetry spans and JSONL events provide execution visibility.

## 3. Six nodes in the code
Open `app/agents/graph.py` and point to:
1. `investigator_agent`
2. `resolution_agent`
3. `initial_human_review`
4. `escalate_draft`
5. `supervisor_review`
6. `apply_supervisor_decision`

Explain that `interrupt()` pauses the graph, the API returns the review payload and thread ID, and the resume endpoint continues the same checkpointed thread using `Command(resume=...)`.

## 4. Model configuration
Open `app/agents/model_factory.py`. The agent model defaults to `qwen3.5:4b` on Ollama. Changing `LLM_PROVIDER` to `gemini` selects the Gemini chat model. This is independent of the Gemini embedding model used by Sprint 2 RAG.

## 5. MCP tools
Open `app/mcp_servers/`:
- `operational_server.py`: complaint and customer/account read tools.
- `policy_server.py`: approved policy search via existing RAG retrieval.
- `resolution_server.py`: draft, escalation and human decision tools.
Open `app/agents/mcp_client.py` to show the separate tool allowlists.

## 6. Human approval and least privilege
The Investigator receives read-only tools. The Resolver receives draft creation only. The model loops do not receive escalation or decision tools. The API validates Analyst/Supervisor role headers and allowed decisions before resuming the graph. In this local demonstration, headers are a development role stub, not production authentication.

## 7. Observability
Open `app/observability/tracing.py` and `app/observability/events.py`. Graph and MCP steps create spans; event records are appended to `logs/sprint3_events.jsonl` with timestamps and trace IDs.

## 8. Live demonstration
1. Start Ollama and ensure `qwen3.5:4b` is available.
2. Start FastAPI.
3. Start `POST /agent/workflows` with complaint ID 1 and Analyst headers.
4. Show the returned interrupt payload and thread ID.
5. Resume with Analyst `approve` or `escalate`.
6. If escalated, show that Analyst cannot submit the Supervisor decision; then resume as Supervisor.
7. Open the JSONL event log.
8. Optionally call `/answers/grounded` to show Sprint 2 remains integrated.

## 9. Limitations to state honestly
- The local demo uses an in-memory LangGraph checkpointer; restart loses pending workflow threads.
- The demo role headers are not real authentication and must be replaced by verified identity claims in a deployed environment. The numeric approval threshold is intentionally not invented; configure it from the course-provided approval matrix.
- The system records decisions on drafts but does not execute financial actions or close complaint cases.
- RAG retrieval still needs the configured Gemini embedding API key, even when the agent chat model is local Qwen.
