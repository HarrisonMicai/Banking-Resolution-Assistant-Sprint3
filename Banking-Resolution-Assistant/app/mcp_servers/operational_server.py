from __future__ import annotations
from mcp.server.fastmcp import FastMCP

from app.database.connection import SessionLocal
from app.models.models import Complaint, Customer, Account, AccountTransactionEvidence
from app.observability.events import log_event
from app.observability.tracing import get_tracer

tracer = get_tracer()


def get_complaint_case(complaint_id: int) -> dict:
    """Read a complaint record and its current status from the operational database."""
    with tracer.start_as_current_span("mcp.get_complaint_case"):
        db = SessionLocal()
        try:
            complaint = db.query(Complaint).filter(
                Complaint.complaint_id == complaint_id
            ).first()
            if complaint is None:
                return {"found": False, "complaint_id": complaint_id}
            result = {
                "found": True,
                "complaint_id": complaint.complaint_id,
                "customer_id": complaint.customer_id,
                "account_id": complaint.account_id,
                "category": complaint.category.value,
                "priority": complaint.priority.value,
                "description": complaint.description,
                "status": complaint.status.value,
            }
            log_event("mcp.complaint_lookup", complaint_id=complaint_id)
            return result
        finally:
            db.close()


def list_new_complaints(after_complaint_id: int = 0, limit: int = 20) -> list[dict]:
    """List complaints (tickets) inserted after the given ID; read-only."""
    with tracer.start_as_current_span("mcp.list_new_complaints"):
        db = SessionLocal()
        try:
            rows = (
                db.query(Complaint)
                .filter(Complaint.complaint_id > after_complaint_id)
                .order_by(Complaint.complaint_id)
                .limit(max(1, min(limit, 100)))
                .all()
            )
            return [
                {"complaint_id": c.complaint_id, "status": c.status.value}
                for c in rows
            ]
        finally:
            db.close()


def get_customer_account_facts(complaint_id: int) -> dict:
    """Read verified customer and account facts linked to a complaint; read-only."""
    with tracer.start_as_current_span("mcp.get_customer_account_facts"):
        db = SessionLocal()
        try:
            complaint = db.query(Complaint).filter(
                Complaint.complaint_id == complaint_id
            ).first()
            if complaint is None:
                return {"found": False, "reason": "Complaint not found"}
            customer = db.query(Customer).filter(
                Customer.customer_id == complaint.customer_id
            ).first()
            account = db.query(Account).filter(
                Account.account_id == complaint.account_id
            ).first()
            if not customer or not account or account.customer_id != customer.customer_id:
                return {"found": False, "reason": "Complaint customer and account do not match"}
            records = (
                db.query(AccountTransactionEvidence)
                .filter(AccountTransactionEvidence.account_id == account.account_id)
                .order_by(AccountTransactionEvidence.transaction_date, AccountTransactionEvidence.evidence_id)
                .all()
            )
            return {
                "found": True,
                "customer": (
                    {"customer_id": customer.customer_id, "name": customer.name}
                    if customer else None
                ),
                "account": (
                    {"account_id": account.account_id,
                     "account_type": account.account_type,
                     "balance": account.balance}
                    if account else None
                ),
                "source": "operational_database",
                "verified": True,
                "transaction_history": {
                    "availability": "partial" if records else "unavailable",
                    "complete": False,
                    "verified": False,
                    "source": "manually_entered",
                    "records": [
                        {
                            "evidence_id": row.evidence_id,
                            "source_reference": row.source_reference,
                            "transaction_date": row.transaction_date.isoformat(),
                            "amount": row.amount,
                            "currency": row.currency,
                            "direction": row.direction,
                            "kind": row.kind,
                            "description": row.description,
                            "recorded_by": row.recorded_by,
                            "recorded_at": row.recorded_at.isoformat(),
                        }
                        for row in records
                    ],
                },
            }
        finally:
            db.close()


def create_mcp_server() -> FastMCP:
    server = FastMCP("Complaint Operational Lookup Server", stateless_http=True, json_response=True)
    for tool in (get_complaint_case, list_new_complaints, get_customer_account_facts):
        server.add_tool(tool)
    return server


mcp = create_mcp_server()
