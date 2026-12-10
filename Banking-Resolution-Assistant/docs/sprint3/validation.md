# Build Validation

Validated in the packaging environment:

- All Python files under `app/` passed `compileall` syntax compilation.
- Sprint 3 focused unit tests: **9 passed**.
- draw.io XML parsed successfully.
- The ZIP was built from the supplied Sprint 2 archive with virtual environments, bytecode caches, `.git`, and `.env` secret files excluded.

Not validated in this packaging environment:

- Full FastAPI startup with MCP lifespan because the environment does not have LangGraph, LangChain, Ollama integration, MCP, ChromaDB, or Google GenAI packages installed.
- Live Qwen3.5:4B tool-calling behavior.
- Live Gemini embedding retrieval and ChromaDB query.
- End-to-end human interrupt/resume against running MCP endpoints.

After installing `requirements.txt` and configuring both `.env` files, run the setup and acceptance checks in `docs/sprint3/README.md` on the target Windows machine before presenting it as an end-to-end tested runtime.
