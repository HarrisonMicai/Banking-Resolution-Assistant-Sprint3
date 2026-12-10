# Sprint 3 Implementation Plan

1. Preserve the existing Sprint 2 FastAPI, database, RAG, ChromaDB and grounded-answer modules.
2. Add model factory with Ollama Qwen3.5:4B default and Gemini alternative.
3. Implement three FastMCP servers with six tools.
4. Connect MCP tools to LangChain agents using the MCP adapter.
5. Implement Investigator and Resolver `create_agent` loops with separate tool scopes.
6. Build the six-node LangGraph StateGraph.
7. Add interrupt/resume human approval checkpoints with a configurable, externally supplied amount threshold for Analyst versus Supervisor routing.
8. Add role validation, least-privilege tool exposure and no-autonomous-financial-action boundaries.
9. Instrument graph and tool stages with OpenTelemetry and append JSONL events.
10. Add API start/resume endpoints, evaluation cases and regression tests.
11. Verify Sprint 2 RAG remains available and run a complete complaint workflow demonstration.
