# Sprint 3 Tool Catalogue

| Tool | MCP server | Purpose | Permission | Model exposure |
|---|---|---|---|---|
| `get_complaint_case` | operational | Read complaint ID, customer/account IDs, category, priority, description and status | complaint:read | Fixed investigation code |
| `get_customer_account_facts` | operational | Read customer/account facts and unverified transaction-history metadata | customer:read | Fixed investigation code |
| `search_approved_policies` | policy | Search approved Public/Internal policy chunks through Sprint 2 RetrievalService | policy:read | Fixed investigation code |
| `create_resolution_draft` | resolution | Save a non-binding recommendation draft | draft:create | State-bound Resolver tool |
| `record_escalation` | resolution | Record analyst escalation request for Supervisor review | review:analyst | Graph node only |
| `record_human_decision` | resolution | Record human approve/reject decision against the draft | decision:record | Graph node only |

## Least-privilege design
The Investigator agent can inspect a bounded summary and select a review priority;
it cannot call arbitrary MCP tools or write data. The Resolver agent can call only
a state-bound tool that saves the predefined draft. The graph invokes escalation
and decision tools only after a human response has been validated by the workflow API.

## Data boundaries
The operational tools are read-only. Policy retrieval reuses the existing Sprint 2 RAG retrieval service and filters to approved documents. The draft server writes only to the Sprint 3 draft/event SQLite store. No tool performs refunds, fee reversals, account adjustments, customer communication or complaint closure.
