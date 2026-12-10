
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Date,
    DateTime,
    ForeignKey,
    Enum as SQLAlchemyEnum,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from app.database.base import Base


# -------------------------
# ENUMS
# -------------------------

class ComplaintCategory(Enum):
    BILLING = "BILLING"
    FRAUD = "FRAUD"
    SERVICE = "SERVICE"
    ACCOUNT_MANAGEMENT = "ACCOUNT_MANAGEMENT"


class ComplaintPriority(Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    URGENT = "URGENT"


class ComplaintStatus(Enum):
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"
    REJECTED = "REJECTED"

    @classmethod
    def valid_transitions(cls):
        return {
            cls.SUBMITTED: [cls.UNDER_REVIEW, cls.REJECTED],
            cls.UNDER_REVIEW: [
                cls.RESOLVED,
                cls.CLOSED,
                cls.REJECTED
            ],
            cls.RESOLVED: [cls.CLOSED],
            cls.CLOSED: [],
            cls.REJECTED: []
        }


# -------------------------
# CUSTOMER TABLE
# -------------------------

class Customer(Base):
    __tablename__ = "customers"

    customer_id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, index=True)
    email = Column(String, unique=True, nullable=False, index=True)

    # Relationships
    accounts = relationship("Account", back_populates="customer")
    complaints = relationship("Complaint", back_populates="customer")

 

# -------------------------
# ACCOUNT TABLE
# -------------------------

class Account(Base):
    __tablename__ = "accounts"

    account_id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.customer_id"), nullable=False)
    account_type = Column(String, nullable=False)
    balance = Column(Float, nullable=False, default=0.0)

    # Relationships
    customer = relationship("Customer", back_populates="accounts")
    complaints = relationship("Complaint", back_populates="account")


class AccountTransactionEvidence(Base):
    __tablename__ = "account_transaction_evidence"
    __table_args__ = (
        UniqueConstraint("account_id", "source_reference", name="uq_transaction_evidence_source"),
    )

    evidence_id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("accounts.account_id"), nullable=False, index=True)
    source_reference = Column(String(128), nullable=False)
    transaction_date = Column(Date, nullable=False)
    amount = Column(String(32), nullable=False)
    currency = Column(String(3), nullable=False)
    direction = Column(String(6), nullable=False)
    kind = Column(String(11), nullable=False)
    description = Column(String(500), nullable=False)
    recorded_by = Column(String(128), nullable=False)
    recorded_at = Column(DateTime, nullable=False, default=datetime.utcnow)


# -------------------------
# COMPLAINT TABLE
# -------------------------

class Complaint(Base):
    __tablename__ = "complaints"

    def __init__(self, **kwargs):
        kwargs.setdefault("status", ComplaintStatus.SUBMITTED)
        super().__init__(**kwargs)

    complaint_id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.customer_id"), nullable=False)
    account_id = Column(Integer, ForeignKey("accounts.account_id"), nullable=False)

    category = Column(
        SQLAlchemyEnum(ComplaintCategory),
        nullable=False
    )

    priority = Column(
        SQLAlchemyEnum(ComplaintPriority),
        nullable=False
    )

    description = Column(Text, nullable=False)

    status = Column(
        SQLAlchemyEnum(ComplaintStatus),
        nullable=False,
        default=ComplaintStatus.SUBMITTED
    )

    # Relationships
    customer = relationship("Customer", back_populates="complaints")
    account = relationship("Account", back_populates="complaints")

    status_history = relationship(
        "ComplaintStatusEvent",
        back_populates="complaint",
        cascade="all, delete-orphan",
        order_by="ComplaintStatusEvent.timestamp"
    )

    # Business logic for status transitions
    def transition_status(
        self,
        new_status: ComplaintStatus,
        event_id: int,
        notes: Optional[str] = None
    ):

        allowed = ComplaintStatus.valid_transitions().get(
            self.status, []
        )

        if new_status not in allowed:
            raise ValueError(
                f"Invalid status transition from "
                f"{self.status.name} to {new_status.name}"
            )

        event = ComplaintStatusEvent(
            event_id=event_id,
            previous_status=self.status,
            new_status=new_status,
            notes=notes
        )

        self.status_history.append(event)
        self.status = new_status


# -------------------------
# COMPLAINT STATUS EVENT TABLE
# -------------------------

class ComplaintStatusEvent(Base):
    __tablename__ = "complaint_status_events"

    event_id = Column(Integer, primary_key=True, index=True)

    complaint_id = Column(
        Integer,
        ForeignKey("complaints.complaint_id"),
        nullable=False
    )

    previous_status = Column(
        SQLAlchemyEnum(ComplaintStatus),
        nullable=True
    )

    new_status = Column(
        SQLAlchemyEnum(ComplaintStatus),
        nullable=False
    )

    timestamp = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    notes = Column(Text, nullable=True)

    # Relationship
    complaint = relationship(
        "Complaint",
        back_populates="status_history"
    )


class ComplaintSoftDeletion(Base):
    __tablename__ = "complaint_soft_deletions"

    complaint_id = Column(
        Integer,
        ForeignKey("complaints.complaint_id"),
        primary_key=True,
    )
    deleted_by = Column(String, nullable=False)
    deleted_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
