from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.api.service_errors import raise_http_exception
from app.database.connection import get_db
from app.schemas.account_schema import (
    AccountCreate, AccountRead, TransactionEvidenceCreate, TransactionEvidenceRead,
)
from app.security.permissions import require_role
from app.observability.events import log_event
from app.services.account_service import AccountService
from app.services.dependencies import get_account_service
from app.services.exceptions import ServiceError

router = APIRouter(prefix="/accounts", tags=["Accounts"])


@router.post("", response_model=AccountRead, status_code=status.HTTP_201_CREATED)
def create_account(
    account_data: AccountCreate,
    db: Session = Depends(get_db),
    service: AccountService = Depends(get_account_service),
):
    try:
        return service.create_account(
            db,
            customer_id=account_data.customer_id,
            account_type=account_data.account_type,
            balance=account_data.balance,
        )
    except ServiceError as exc:
        raise_http_exception(exc)

@router.get("", response_model=list[AccountRead])
def list_accounts(
    customer_id: int | None = None,
    db: Session = Depends(get_db),
    service: AccountService = Depends(get_account_service),
):
    return service.list_accounts(db, customer_id)

@router.get("/{account_id}", response_model=AccountRead)
def get_account(
    account_id: int,
    db: Session = Depends(get_db),
    service: AccountService = Depends(get_account_service),
):
    try:
        return service.get_account(db, account_id)
    except ServiceError as exc:
        raise_http_exception(exc)


@router.post("/{account_id}/transaction-evidence", response_model=TransactionEvidenceRead,
             status_code=status.HTTP_201_CREATED)
def add_transaction_evidence(
    account_id: int,
    entry: TransactionEvidenceCreate,
    x_actor_id: str = Header(..., alias="X-Actor-ID"),
    x_actor_role: str = Header(..., alias="X-Actor-Role"),
    db: Session = Depends(get_db),
    service: AccountService = Depends(get_account_service),
):
    require_role(x_actor_role, {"analyst", "supervisor"})
    if not x_actor_id.strip() or len(x_actor_id) > 128:
        raise HTTPException(status_code=422, detail="A valid actor ID is required")
    try:
        result = service.record_transaction_evidence(db, account_id, entry, x_actor_id.strip())
    except ServiceError as exc:
        raise_http_exception(exc)
    log_event("account.transaction_evidence_recorded", account_id=account_id,
              evidence_id=result.evidence_id, actor_id=x_actor_id.strip())
    return result

@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    account_id: int,
    db: Session = Depends(get_db),
    service: AccountService = Depends(get_account_service),
):
    try:
        service.delete_account(db, account_id)
    except ServiceError as exc:
        raise_http_exception(exc)