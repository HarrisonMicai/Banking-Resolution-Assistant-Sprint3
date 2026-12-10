from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routes import accounts
from app.database.base import Base
from app.database.connection import get_db
from app.mcp_servers import operational_server
from app.models import Account, Complaint, ComplaintCategory, ComplaintPriority, Customer


def test_transaction_entry_and_account_isolation(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'operational.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions.begin() as db:
        db.add_all([
            Customer(customer_id=1, name="Synthetic One", email="one@example.invalid"),
            Customer(customer_id=2, name="Synthetic Two", email="two@example.invalid"),
            Account(account_id=1, customer_id=1, account_type="CHECKING", balance=0),
            Account(account_id=2, customer_id=2, account_type="CHECKING", balance=0),
            Complaint(complaint_id=1, customer_id=1, account_id=1,
                      category=ComplaintCategory.BILLING, priority=ComplaintPriority.HIGH,
                      description="Disputed fee"),
            Complaint(complaint_id=2, customer_id=2, account_id=2,
                      category=ComplaintCategory.BILLING, priority=ComplaintPriority.HIGH,
                      description="Different account"),
        ])

    def session_dependency():
        with sessions() as db:
            yield db

    app = FastAPI()
    app.include_router(accounts.router)
    app.dependency_overrides[get_db] = session_dependency
    monkeypatch.setattr(operational_server, "SessionLocal", sessions)
    monkeypatch.setattr(accounts, "log_event", lambda *args, **kwargs: None)
    headers = {"X-Actor-ID": "analyst", "X-Actor-Role": "analyst"}
    entry = {
        "source_reference": "statement-line-1", "transaction_date": "2026-01-02",
        "amount": "12.50", "currency": "USD", "direction": "debit",
        "kind": "fee", "description": "Fee from supplied statement",
    }

    with TestClient(app) as client:
        before = operational_server.get_customer_account_facts(1)["transaction_history"]
        assert before == {"availability": "unavailable", "complete": False,
                          "verified": False, "source": "manually_entered", "records": []}
        response = client.post("/accounts/1/transaction-evidence", headers=headers, json=entry)
        assert response.status_code == 201
        assert response.json()["amount"] == "12.50"
        assert response.json()["recorded_by"] == "analyst"
        assert client.post("/accounts/1/transaction-evidence", headers=headers, json=entry).status_code == 409
        assert client.post("/accounts/999/transaction-evidence", headers=headers, json=entry).status_code == 404
        assert client.post("/accounts/1/transaction-evidence", headers=headers,
                           json={**entry, "source_reference": "other", "amount": "-2"}).status_code == 422
        assert client.post("/accounts/1/transaction-evidence", headers=headers,
                           json={**entry, "source_reference": "other", "currency": "usd"}).status_code == 422
        assert client.post("/accounts/1/transaction-evidence",
                           headers={**headers, "X-Actor-Role": "agent"}, json=entry).status_code == 403

        history = operational_server.get_customer_account_facts(1)["transaction_history"]
        assert history["availability"] == "partial"
        assert history["complete"] is False and history["verified"] is False
        assert len(history["records"]) == 1
        assert history["records"][0]["amount"] == "12.50"
        assert operational_server.get_customer_account_facts(2)["transaction_history"]["availability"] == "unavailable"
    engine.dispose()
