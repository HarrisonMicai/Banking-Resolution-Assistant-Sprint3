from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class AccountCreate(BaseModel):
    customer_id: int
    account_type: str
    balance: float = 0.0


class AccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_id: int
    customer_id: int
    account_type: str
    balance: float


class TransactionEvidenceCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    source_reference: str = Field(min_length=1, max_length=128)
    transaction_date: date
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=4, allow_inf_nan=False)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    direction: Literal["debit", "credit"]
    kind: Literal["fee", "transaction"]
    description: str = Field(min_length=1, max_length=500)


class TransactionEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    evidence_id: int
    account_id: int
    source_reference: str
    transaction_date: date
    amount: str
    currency: str
    direction: str
    kind: str
    description: str
    recorded_by: str
    recorded_at: datetime
