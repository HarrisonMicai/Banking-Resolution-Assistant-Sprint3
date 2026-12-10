# Sprint 3 Specification — Multi-Agent Complaint Resolution Assistant

This document records the original targets. For the current implementation and
its safety limitations, see [README.md](./README.md). In particular, the current
graph has additional Guard nodes, blocks financial amounts, and requires Ollama
for the workflow rather than switching between Ollama and Gemini.

## Goal
Extend the Sprint 2 Banking Resolution Assistant with two cooperating agents, MCP tools, a controlled human review workflow, least-privilege tool exposure, and observable execution.

## Functional scope
- The Investigator retrieves complaint details, customer/account facts, and approved policy evidence.
- The Resolver prepares and saves a non-binding recommendation draft from the investigation.
- A six-node LangGraph coordinates agent execution, amount-based initial reviewer routing, escalation, Supervisor review, and decision recording.
- Each workflow pauses for an Analyst decision. Escalated drafts pause for a Supervisor decision.
- Three FastMCP servers expose six tools.
- Model provider configuration selects local Ollama Qwen3.5:4B or Gemini.
- OpenTelemetry spans and JSONL events record execution.

## Safety boundaries
- Agents cannot approve their own recommendations.
- The Investigator receives read-only tools.
- The Resolver receives draft creation only.
- Escalation and human decision tools are invoked by workflow nodes, not exposed to the model loops.
- The system does not issue refunds, reverse fees, adjust accounts, contact customers, or close complaints.
- Existing Sprint 2 RAG retrieval and Gemini embeddings remain separate from the agent chat model.

## Acceptance criteria
1. The existing `/answers/grounded` endpoint remains available.
2. Investigator and Resolver are implemented using LangChain `create_agent`.
3. LangGraph contains six named nodes.
4. Three FastMCP servers expose the six documented tools.
5. The Investigator and Resolver receive different tool allowlists.
6. Every workflow pauses for human review; a configured approval threshold routes high proposed amounts to a Supervisor and lower amounts to an Analyst.
7. Escalation requires a Supervisor decision.
8. Unauthorized roles and invalid decisions are rejected by the workflow API.
9. OpenTelemetry spans are created for graph, human, and MCP tool stages.
10. JSONL events are written with timestamp and event name.
11. A model-provider environment setting switches between Ollama and Gemini without changing RAG embedding configuration.
