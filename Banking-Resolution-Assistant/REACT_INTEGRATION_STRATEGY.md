# React Integration Strategy for Banking Resolution Assistant

## Executive Summary
This document outlines a phased approach to integrate React + TypeScript frontend into your existing Python backend workflow without disrupting current operations.

**Current State:** Python FastAPI backend with agent-based complaint resolution workflow
**Target State:** Decoupled React frontend + Python backend architecture
**Scope:** Frontend UI for complaint management, drafts, reviews, and reporting

---

## 1. CURRENT WORKFLOW ANALYSIS

### 1.1 Existing System Components
- **Backend:** Python FastAPI application
  - Agents: Investigator, Resolver, Guard, Reporter
  - MCP Servers: Complaint lookup, draft creation, policy search, guard review recording
  - Database: SQLite (customer.db, sprint3_state.db, workflow_checkpoints.sqlite)
  - Core Workflow: Complaint → Investigation → Resolution → Review → Report

- **Data Flow:** 
  ```
  API Endpoints → Agents → Services → Database
  Events logged to: sprint3_events.jsonl
  ```

- **Current UI Access:** Likely CLI or manual API calls
  - No dedicated frontend UI exists yet

---

## 2. REACT INTEGRATION APPROACH

### 2.1 Architecture Decision: **Decoupled Frontend + Backend**

```
┌─────────────────────────────────────────────────────────────┐
│                    USER BROWSER                             │
├─────────────────────────────────────────────────────────────┤
│  React + TypeScript Frontend (Port 3000)                    │
│  ├─ Components (Complaints, Drafts, Reviews, Reports)      │
│  ├─ State Management (Zustand/Redux)                       │
│  ├─ React Query (Server state sync)                        │
│  └─ Type Safety (Full TypeScript)                          │
├─────────────────────────────────────────────────────────────┤
│  API Layer (Axios/Fetch)                                   │
├─────────────────────────────────────────────────────────────┤
│  Backend API (Port 8000)                                    │
│  Python FastAPI                                             │
│  ├─ Agents (Investigator, Resolver, Guard, Reporter)       │
│  ├─ MCP Servers                                             │
│  ├─ Services (Complaint, Draft, Policy, Review)            │
│  └─ Database (SQLite)                                       │
└─────────────────────────────────────────────────────────────┘
```

**Advantages:**
- Independent deployment cycles
- Clear separation of concerns
- Backend remains unchanged
- Frontend can iterate faster
- Easier testing and maintenance

---

## 3. WORKFLOW CHANGES

### 3.1 Development Workflow

**Current:** Backend-only development with CLI/manual testing

**Future:** Dual-stack development

```
Phase 1 (Weeks 1-2): Foundation
├─ Backend: No changes (continues running)
├─ Frontend: Project setup, types, API contracts
└─ Workflow: Backend team continues, Frontend team builds in parallel

Phase 2 (Weeks 3-4): Core Pages
├─ Backend: Optimize/document API endpoints
├─ Frontend: Build main pages with API integration
└─ Workflow: Integration testing between stacks

Phase 3 (Weeks 5+): Feature Completion
├─ Backend: Support new API requirements
├─ Frontend: Polish, testing, deployment prep
└─ Workflow: Synchronized releases
```

### 3.2 Team Responsibilities

| Role | Backend (Python) | Frontend (React) | Shared |
|------|------------------|------------------|--------|
| Investigator Agent | ✓ | | |
| Resolver Agent | ✓ | | |
| Guard Agent | ✓ | | |
| Reporter Agent | ✓ | | |
| API Endpoints | ✓ | | ✓ |
| Database Schema | ✓ | | |
| Complaint Display | | ✓ | ✓ |
| Draft Editor | | ✓ | ✓ |
| Review Forms | | ✓ | ✓ |
| Report Generation | ✓ | ✓ | ✓ |
| Authentication | ✓ | ✓ | ✓ |
| Logging/Events | ✓ | ✓ | |

---

## 4. INTEGRATION POINTS (Critical Decisions)

### 4.1 API Contract Definition
**Decision Required:** How will frontend communicate with backend?

**Options:**
```
Option A: REST API (Simple, Recommended)
├─ GET /api/complaints
├─ POST /api/complaints/{id}/draft
├─ PATCH /api/complaints/{id}/status
├─ GET /api/drafts/{id}
├─ POST /api/reviews
└─ GET /api/reports/{id}

Option B: GraphQL (Flexible, More Complex)
├─ Query complaints(filter, sort, pagination)
├─ Mutation createDraft(complaintId, content)
├─ Subscription onComplaintUpdate
└─ Query getReport(id)

Option C: Hybrid (REST + WebSockets for real-time)
├─ REST for CRUD operations
├─ WebSocket for live complaint updates
└─ Server-Sent Events for agent progress
```

**Recommendation:** REST API with optional WebSockets for real-time updates

### 4.2 Authentication & Authorization
**Decision Required:** How will users authenticate?

**Options:**
```
Option A: JWT-based (Stateless, Recommended)
├─ Login endpoint returns JWT token
├─ Token stored in localStorage
├─ Token sent in Authorization header
├─ Token refresh mechanism needed
└─ Backend validates token on each request

Option B: Session-based (Stateful)
├─ Login endpoint creates session
├─ Session stored server-side
├─ Cookie-based session management
└─ Less suitable for React SPAs

Option C: OAuth2 / OIDC (Enterprise)
├─ Delegate to identity provider
├─ More complex setup
└─ Better for multi-system integration
```

**Recommendation:** JWT-based with refresh tokens

### 4.3 Real-time Updates
**Decision Required:** How will frontend stay updated?

**Options:**
```
Option A: Polling (Simple, Less Efficient)
├─ Frontend periodically fetches complaint status
├─ Every 5-10 seconds
└─ Higher API load

Option B: WebSockets (Real-time, More Complex)
├─ Bidirectional communication
├─ Server pushes updates to clients
├─ Lower latency
└─ Requires WebSocket infrastructure

Option C: Server-Sent Events (Real-time, Simpler)
├─ One-way communication (server → client)
├─ Easier to implement than WebSockets
├─ Sufficient for most notifications
└─ No browser compatibility issues
```

**Recommendation:** Server-Sent Events for status updates + React Query polling for data sync

### 4.4 State Management Strategy
**Decision Required:** How will frontend manage state?

**Options:**
```
Option A: Zustand (Lightweight, Recommended)
├─ Simple API
├─ Minimal boilerplate
├─ Perfect for medium-sized apps
└─ Works well with React Query

Option B: Redux Toolkit (Powerful, More Boilerplate)
├─ Large ecosystem
├─ Better for very complex state
├─ More developer tooling
└─ Steeper learning curve

Option C: Jotai/Recoil (Atom-based)
├─ Modern approach
├─ Minimal API
├─ Good for distributed state
└─ Less mature ecosystem
```

**Recommendation:** Zustand for auth & UI state + React Query for server state

---

## 5. TECHNICAL ARCHITECTURE

### 5.1 Directory Structure

```
banking-resolution-assistant/
├── backend/                          (Python - Existing)
│   ├── app/
│   │   ├── agents/
│   │   ├── api/
│   │   ├── services/
│   │   └── database/
│   ├── requirements.txt
│   └── main.py
│
├── frontend/                         (React - NEW)
│   ├── src/
│   │   ├── components/              (Reusable UI components)
│   │   │   ├── common/              (Button, Input, Modal, etc)
│   │   │   ├── layout/              (Header, Sidebar, Footer)
│   │   │   └── features/            (Complaint, Draft, Review components)
│   │   ├── pages/                   (Full page components)
│   │   │   ├── LoginPage
│   │   │   ├── DashboardPage
│   │   │   ├── ComplaintsListPage
│   │   │   ├── ComplaintDetailPage
│   │   │   └── DraftEditorPage
│   │   ├── services/                (API calls)
│   │   │   ├── api.ts               (Axios setup)
│   │   │   ├── complaintService.ts
│   │   │   ├── draftService.ts
│   │   │   └── authService.ts
│   │   ├── stores/                  (Zustand stores)
│   │   │   ├── authStore.ts
│   │   │   └── complaintStore.ts
│   │   ├── hooks/                   (Custom React hooks)
│   │   │   ├── useComplaints.ts
│   │   │   ├── useAuth.ts
│   │   │   └── useDraft.ts
│   │   ├── types/                   (TypeScript interfaces)
│   │   │   ├── complaint.ts
│   │   │   ├── user.ts
│   │   │   ├── draft.ts
│   │   │   └── api.ts
│   │   ├── styles/                  (Global styles)
│   │   ├── utils/                   (Helper functions)
│   │   ├── App.tsx                  (Main App component)
│   │   └── main.tsx                 (Entry point)
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
│
└── docs/
    └── REACT_INTEGRATION_STRATEGY.md (this file)
```

### 5.2 API Contract Example

**Backend Provides:**
```python
# GET /api/complaints
Response: {
  "success": true,
  "data": [{
    "id": 1,
    "customerId": "CUST_123",
    "status": "investigating",  # open | investigating | resolved | closed
    "description": "...",
    "createdAt": "2026-12-07T10:41:02Z",
    "updatedAt": "2026-12-07T10:41:02Z"
  }]
}

# GET /api/complaints/{id}
Response: {
  "success": true,
  "data": {
    "id": 1,
    "customerId": "CUST_123",
    "status": "investigating",
    "description": "...",
    "investigation": {...},
    "draft": {
      "id": "uuid",
      "content": "...",
      "status": "draft"
    },
    "review": {...},
    "report": {...}
  }
}

# POST /api/complaints/{id}/draft
Request: { "content": "..." }
Response: { "success": true, "data": { "id": "uuid", ... } }

# POST /api/complaints/{id}/review
Request: { "feedback": "...", "passed": true/false }
Response: { "success": true }
```

---

## 6. DEVELOPMENT PHASES & GATES

### Phase 1: Foundation & Setup (Week 1)
**Objectives:**
- [ ] Decide on API contract (REST vs GraphQL)
- [ ] Decide on auth strategy (JWT vs Session)
- [ ] Create API documentation
- [ ] Setup React project structure
- [ ] Define TypeScript types from backend models

**Deliverables:**
- API specification document
- Project repository structure
- Type definitions file
- Development environment setup guide

**Gate:** API contract approved by both teams

---

### Phase 2: Core Infrastructure (Week 2)
**Objectives:**
- [ ] Implement backend API endpoints
- [ ] Setup authentication (JWT + refresh tokens)
- [ ] Implement React routing structure
- [ ] Setup state management (Zustand)
- [ ] Create API service layer with TypeScript

**Deliverables:**
- Working API endpoints with proper error handling
- Authentication middleware
- React app structure with routing
- API client library

**Gate:** Backend API tested, Frontend authentication flow working

---

### Phase 3: Page Implementation (Weeks 3-4)
**Objectives:**
- [ ] Build LoginPage
- [ ] Build DashboardPage (overview, metrics)
- [ ] Build ComplaintsListPage (table, filters, search)
- [ ] Build ComplaintDetailPage (full workflow view)
- [ ] Build DraftEditorPage
- [ ] Add form validation

**Deliverables:**
- All main pages functional
- Forms with validation
- Loading states and error handling
- User feedback (toasts, notifications)

**Gate:** Manual testing on main workflows completed

---

### Phase 4: Integration & Testing (Week 5)
**Objectives:**
- [ ] End-to-end testing (UI → API → Backend)
- [ ] Performance testing
- [ ] Security testing (XSS, CSRF, auth)
- [ ] Accessibility testing (a11y)
- [ ] Cross-browser testing

**Deliverables:**
- Integration test suite
- Performance baseline
- Security audit report
- Accessibility checklist

**Gate:** No critical issues, performance acceptable

---

### Phase 5: Polish & Launch (Week 6)
**Objectives:**
- [ ] Bug fixes from testing
- [ ] User feedback incorporation
- [ ] Documentation
- [ ] Deployment pipeline setup
- [ ] Monitoring/logging setup

**Deliverables:**
- Bug fixes applied
- User documentation
- Developer documentation
- CI/CD pipeline

**Gate:** Ready for production

---

## 7. TESTING STRATEGY

### 7.1 Frontend Testing Layers
```
Unit Tests (Vitest + React Testing Library)
├─ Individual components
├─ Custom hooks
├─ Utility functions
└─ Store actions

Integration Tests
├─ User workflows (login → complaint view → draft)
├─ API error handling
├─ Authentication flow
└─ Form submission

E2E Tests (Playwright)
├─ Full user journeys
├─ Real backend integration
├─ Browser compatibility
└─ Responsive design
```

### 7.2 Backend Testing Layers
```
Unit Tests (pytest)
├─ Agent logic
├─ Service functions
└─ Utility functions

Integration Tests
├─ API endpoints
├─ Database operations
├─ MCP server interactions
└─ Workflow execution

API Contract Tests
├─ Request/response validation
├─ Status codes
├─ Error handling
└─ Performance
```

### 7.3 E2E Test Scenarios
```
Scenario 1: Create and investigate complaint
├─ User logs in
├─ Creates new complaint
├─ Investigator agent runs
├─ User views results
└─ System logs events

Scenario 2: Draft and review resolution
├─ User views complaint
├─ Creates draft resolution
├─ Guard reviews draft
├─ User sees feedback
└─ Updates draft

Scenario 3: Complete workflow
├─ Complaint creation
├─ Investigation
├─ Resolution draft
├─ Guard review (multiple iterations)
├─ Report generation
└─ Complaint closure
```

---

## 8. DEPLOYMENT STRATEGY

### 8.1 Environment Setup

**Development:**
- Backend: `python main.py` (port 8000)
- Frontend: `npm run dev` (port 3000)
- Database: SQLite (local)
- Communication: HTTP/REST

**Staging:**
- Backend: Docker container
- Frontend: Vite build artifacts
- Database: SQLite or PostgreSQL
- Communication: HTTPS/REST

**Production:**
- Backend: Containerized (Docker/Azure Container Instances)
- Frontend: Static hosting (Azure Static Web Apps / Netlify)
- Database: Managed PostgreSQL
- Communication: HTTPS/REST with rate limiting

### 8.2 Deployment Architecture

```
┌─ Azure Static Web Apps (Frontend)
│  ├─ React app distribution
│  ├─ Automatic deployments from GitHub
│  └─ Global CDN
│
├─ Azure App Service / Container Instances (Backend)
│  ├─ Python FastAPI application
│  ├─ Agents and MCP servers
│  └─ API endpoints
│
├─ Azure Database for PostgreSQL (Data)
│  ├─ Persistent data storage
│  ├─ Backups and failover
│  └─ Monitoring
│
└─ Azure Application Insights (Monitoring)
   ├─ Frontend metrics
   ├─ Backend logs
   └─ Error tracking
```

---

## 9. CI/CD PIPELINE

### 9.1 GitHub Actions Workflow

```yaml
Triggers: Push to main, Pull requests

Frontend Pipeline:
├─ Install dependencies
├─ Lint (ESLint)
├─ Type check (TypeScript)
├─ Run tests (Vitest)
├─ Build (Vite)
├─ Deploy to staging (on PR)
└─ Deploy to production (on merge to main)

Backend Pipeline:
├─ Install dependencies
├─ Lint (Pylint/Black)
├─ Type check (Mypy)
├─ Run tests (pytest)
├─ Security scan (Bandit)
└─ Deploy to production (on merge to main)
```

### 9.2 Deployment Checklist
```
Before Frontend Deploy:
- [ ] All tests passing
- [ ] TypeScript compilation successful
- [ ] No console errors/warnings
- [ ] API endpoint URLs correct for environment
- [ ] Authentication tokens configured

Before Backend Deploy:
- [ ] All tests passing
- [ ] No type errors
- [ ] Database migrations run
- [ ] API documentation updated
- [ ] Environment variables configured

After Any Deploy:
- [ ] Health check endpoint responds
- [ ] Monitoring dashboards show normal metrics
- [ ] Error tracking shows no new issues
- [ ] Smoke tests pass
```

---

## 10. COMMUNICATION PROTOCOL

### 10.1 Frontend-Backend Contract

**API Changes Process:**
1. Backend team plans API changes
2. Document in `docs/API_CHANGES.md`
3. Frontend team reviews and approves
4. Changes implemented with version bump
5. Frontend updates API client
6. Both deployed together (or with backwards compatibility)

**Example:** If adding new field to Complaint
```
Backend: Adds optional field to response
Frontend: Handles old responses gracefully (optional chaining)
Timeline: Can deploy independently, frontend works either way
```

### 10.2 Issue Tracking

```
Frontend Issues: GitHub Issues with label "frontend"
├─ Component bugs
├─ UI/UX improvements
├─ Performance optimizations
└─ Testing gaps

Backend Issues: GitHub Issues with label "backend"
├─ API endpoint improvements
├─ Agent logic fixes
├─ Performance optimizations
└─ Testing gaps

Shared Issues: GitHub Issues with label "integration"
├─ API contract changes
├─ Authentication flow
├─ Deployment coordination
└─ Documentation
```

---

## 11. DEPENDENCIES & TOOLS

### 11.1 Frontend Stack Decisions

| Category | Decision | Reasoning |
|----------|----------|-----------|
| Framework | React 18+ | Industry standard, large ecosystem |
| Language | TypeScript | Type safety, better IDE support |
| Build Tool | Vite | Fast, modern, great DX |
| State Mgmt | Zustand + React Query | Lightweight, well-suited for this use case |
| HTTP Client | Axios | Simple, interceptors for auth |
| Form Handling | React Hook Form | Minimal re-renders, great TypeScript support |
| Validation | Zod | Type-safe schema validation |
| Styling | Tailwind CSS | Utility-first, responsive, fast |
| Component Lib | Headless UI / Radix | Unstyled, accessible components |
| Testing | Vitest + React Testing Library | Fast, modern, React-focused |
| E2E Testing | Playwright | Cross-browser, reliable, fast |
| Routing | React Router v6 | Standard, well-maintained |

### 11.2 Backend Stack Decisions

| Category | Decision | Reasoning |
|----------|----------|-----------|
| Framework | FastAPI (Existing) | No change needed |
| Auth | JWT + Refresh Tokens | Stateless, scalable |
| Validation | Pydantic | Strong TypeScript mapping |
| Testing | pytest (Existing) | Maintain consistency |
| Logging | Structured JSON (Existing) | Maintain event logging pattern |
| Deployment | Docker + Azure | Cloud-native, scalable |

---

## 12. RISK MITIGATION

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|-----------|
| API contract misalignment | Medium | High | Weekly sync meetings, documentation first |
| Backend changes break frontend | Low | High | Versioned APIs, backwards compatibility |
| Performance issues | Medium | Medium | Load testing early, monitoring setup |
| Team coordination delays | Medium | Medium | Clear ownership, automated testing gates |
| Authentication complexity | Low | High | Thorough planning phase, security review |
| Deployment failures | Low | High | Staging environment, automated rollback |
| Browser compatibility issues | Low | Medium | Cross-browser testing, E2E tests |
| Data consistency issues | Low | High | API contract tests, database migrations |

---

## 13. SUCCESS METRICS

### 13.1 Development Metrics
- [ ] On-time delivery of each phase
- [ ] Test coverage > 80%
- [ ] Zero critical bugs in production
- [ ] <5 second page load time
- [ ] 99% API availability

### 13.2 Quality Metrics
- [ ] User satisfaction score > 4.0/5
- [ ] Bug resolution time < 24 hours
- [ ] Security vulnerabilities: 0 critical
- [ ] TypeScript errors: 0 strict mode
- [ ] Accessibility: WCAG 2.1 AA compliant

### 13.3 Business Metrics
- [ ] User adoption rate > 80%
- [ ] Support ticket reduction > 40%
- [ ] Complaint resolution time reduction > 20%
- [ ] User session duration increase
- [ ] Mobile usage support (responsive design)

---

## 14. TIMELINE OVERVIEW

```
Week 1:  Foundation & Planning
         ├─ API contract definition
         ├─ Architecture decisions
         └─ Project setup

Week 2:  Core Infrastructure
         ├─ Backend API implementation
         ├─ Frontend project setup
         └─ Authentication system

Weeks 3-4: Page Implementation
          ├─ Main pages development
          ├─ Component building
          └─ API integration

Week 5:  Integration & Testing
         ├─ E2E testing
         ├─ Performance tuning
         └─ Security review

Week 6:  Polish & Launch
         ├─ Bug fixes
         ├─ Documentation
         └─ Production deployment

Ongoing: Monitoring & Improvements
         ├─ User feedback
         ├─ Performance monitoring
         └─ Feature enhancements
```

---

## 15. NEXT STEPS

### Immediate Actions (This Week)
1. **Review this document** as a team
2. **Make key decisions**:
   - [ ] API design (REST recommended)
   - [ ] Auth strategy (JWT recommended)
   - [ ] State management (Zustand recommended)
   - [ ] Styling approach (Tailwind recommended)

3. **Create API specification document**
   - Define all endpoints
   - Document request/response schemas
   - Define error responses

4. **Setup repository structure**
   - Create `/frontend` directory
   - Create `/docs/api.md`
   - Create GitHub issues for Phase 1 tasks

### This Sprint
5. **Finalize API contract** with backend team
6. **Create TypeScript type definitions**
7. **Setup frontend project** with selected tools
8. **Create component inventory** (what components needed)

### Following Week
9. **Start Phase 2: Core Infrastructure**
10. **Begin parallel development** (frontend & backend teams)

---

## Appendix A: Example API Specification

**Endpoint:** `GET /api/complaints`

**Purpose:** Retrieve paginated list of complaints

**Request:**
```
Query Parameters:
- page: int (default: 1)
- limit: int (default: 10, max: 100)
- status: string (optional: open | investigating | resolved | closed)
- sortBy: string (default: createdAt)
- sortOrder: string (default: desc)

Headers:
- Authorization: Bearer {token}
- Accept: application/json
```

**Response (200):**
```json
{
  "success": true,
  "data": [
    {
      "id": 1,
      "customerId": "CUST_123",
      "status": "investigating",
      "description": "Card charge unauthorized",
      "createdAt": "2026-12-07T10:41:02Z",
      "updatedAt": "2026-12-07T10:41:02Z"
    }
  ],
  "pagination": {
    "page": 1,
    "limit": 10,
    "total": 150,
    "pages": 15
  }
}
```

**Response (401):**
```json
{
  "success": false,
  "error": "Unauthorized - Invalid or expired token"
}
```

---

## Appendix B: Team Coordination Checklist

- [ ] Weekly sync meetings scheduled (Tue/Thu 10 AM)
- [ ] Slack channel created for frontend/backend communication
- [ ] GitHub projects setup for tracking
- [ ] API documentation repository setup
- [ ] Shared decision log created
- [ ] Testing strategy agreed upon
- [ ] Deployment procedure documented
- [ ] Monitoring/logging strategy agreed upon
- [ ] Security review scheduled
- [ ] Performance benchmarks defined

---

## Document Control

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-08 | AI Assistant | Initial strategy document |

**Status:** Ready for Review and Approval

**Next Review Date:** After Phase 1 completion (1 week)
