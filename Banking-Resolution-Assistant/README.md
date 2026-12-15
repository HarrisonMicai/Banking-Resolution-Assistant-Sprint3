# Banking Resolution Assistant

## Project Overview

The Banking Resolution Assistant is a full-stack application that combines a React frontend, FastAPI backend, SQLAlchemy database access, and a multi-agent AI complaint resolution workflow.

The React frontend allows analysts and supervisors to view complaints, manage complaint statuses, and interact with the AI-assisted resolution workflow.

## Frontend Architecture — React

The frontend is built with React and communicates with the FastAPI backend through REST APIs using Axios.

The frontend follows a component-based structure:

```text
src/
├── App.js
├── pages/
│   ├── DashboardPage.jsx
│   └── ComplaintDetailsPage.jsx
├── components/
│   ├── layout/
│   │   └── Header.jsx
│   └── analyst/
│       └── AgentWorkflowPanel.jsx
├── services/
│   └── api.js
└── styles/
    ├── DashboardPage.css
    ├── ComplaintDetailsPage.css
    └── AgentWorkflowPanel.css
```

### API Integration with Axios

The application uses Axios to send HTTP requests from React to FastAPI.

Reusable API functions are centralized in `src/services/api.js`. This keeps HTTP communication separate from the page and component logic.

The frontend uses the following HTTP methods:

| HTTP Method | Purpose | Example |
|---|---|---|
| GET | Retrieve data | Load complaint information |
| POST | Submit data or start an operation | Start an AI workflow |
| PUT | Update existing data | Update complaint status |

The general request flow is:

```text
User interaction
    -> React component
    -> Axios API function
    -> FastAPI endpoint
    -> Service / AI workflow
    -> Database or workflow processing
    -> JSON response
    -> React state update
    -> Updated interface
```

### Key Frontend API Integrations

- **DashboardPage.jsx:** Retrieves complaints and displays them based on the selected Analyst or Supervisor role.
- **ComplaintDetailsPage.jsx:** Retrieves individual complaint information and submits complaint status updates.
- **AgentWorkflowPanel.jsx:** Starts and resumes the LangGraph workflow, submits analyst revisions, and displays investigation findings, recommendations, and human review decisions.
- **api.js:** Centralizes reusable Axios functions for communication with the backend.

React hooks manage the application state and API responses:

- `useState` stores complaint information, workflow results, form values, loading states, and error messages.
- `useEffect` triggers data retrieval when components load or their dependencies change.
- `useCallback` memoizes functions used by components.
- Conditional rendering displays loading indicators, errors, workflow results, and role-specific controls.

The frontend also uses ReactMarkdown to render investigation reports and AI-generated findings.

## API Architecture — FastAPI

The FastAPI application lives in `app/` and follows this request path:

```text
HTTP request
    -> app/main.py (middleware and router registration)
    -> app/api/routes/ (HTTP validation and response mapping)
    -> app/services/ (use-case orchestration and transaction boundaries)
    -> app/repositories/ (SQLAlchemy reads and persistence staging)
    -> app/models/ (ORM tables, relationships, and complaint status rules)
    -> database
```

Routes use FastAPI and Pydantic for the HTTP contract. They pass the SQLAlchemy session and validated values to a service. Services coordinate repositories, commit or roll back use-case transactions, and report expected business errors. Repositories perform ORM queries and stage changes in the session; they do not commit independently.

The complaint service creates the complaint and its initial status event in one transaction.

Pydantic request and response schemas are centralized in `app/schemas/`:

- `customer_schema.py` — customer contracts
- `account_schema.py` — account contracts
- `complaint_schema.py` — complaint contracts
- `health_schema.py` — health responses
- `root_schema.py` — root response
- `error_schema.py` — shared error response

Route modules import these models so FastAPI can validate requests and generate the corresponding OpenAPI schemas.

`app/error_handlers.py` maps HTTP, validation, and database exceptions into the standard API error shape. Middleware in `app/main.py` supplies a correlation ID and writes a structured request log using `app/core/logging_config.py`.

The readiness endpoint probes the same SQLAlchemy engine used by API requests, so it reports whether the API's configured database is reachable.

Authentication is currently disabled. Do not expose this API to untrusted networks or use it with real customer data.

## Database Configuration

The API currently uses SQLAlchemy with the SQLite URL `sqlite:///customer.db`, configured in `app/database/connection.py`.

`get_db` provides and closes a session for each request.

`app/core/config.py` is retained as the central application settings module; its settings are not currently used to construct the API's SQLAlchemy engine.

## Tests

Run the API test suite from the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pytest app\tests -q
```

Integration tests override the database dependency with a fresh in-memory SQLite database, so they do not rely on records in `customer.db`.

## Complaint Analysis Script

The standalone script `complaint_analysis.py` reads `complaints.csv` from the current working directory and writes `complaint_analysis_output.csv` there.

Run it from the repository root with:

```powershell
.\.venv\Scripts\python.exe complaint_analysis.py
```

## Sprint 3 — Multi-Agent Complaint Resolution Assistant

The Sprint 3 implementation is documented in [`docs/sprint3/README.md`](docs/sprint3/README.md).

It adds fixed LangGraph orchestration with LangChain Investigator/Resolver agents, three FastMCP servers, human review interrupts, OpenTelemetry tracing, and JSONL event logging while preserving the Sprint 2 `app/rag/` implementation and ChromaDB collection.

Financial amounts are blocked because transaction evidence is unverified.

### Sprint 3 Documentation

- [`docs/sprint3/README.md`](docs/sprint3/README.md) — installation, execution, and API demo
- [`docs/sprint3/spec.md`](docs/sprint3/spec.md) — Sprint 3 requirements
- [`docs/sprint3/tool_catalogue.md`](docs/sprint3/tool_catalogue.md) — six MCP tools
- [`docs/sprint3/presentation_notes.md`](docs/sprint3/presentation_notes.md) — code walkthrough

The draw.io diagram is delivered separately as `Sprint3_Workflow_Actual.drawio`.