import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


class Charge(Base):
    __tablename__ = "charges"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    lease_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leases.id"))
    type: Mapped[str] = mapped_column(
        Enum(
            "rent", "deposit", "late_fee", "utility",
            "pet_fee", "parking", "other",
            name="charge_type",
        )
    )
    description: Mapped[str] = mapped_column(String(500))
    amount: Mapped[int] = mapped_column(Integer)  # cents
    billing_period: Mapped[str | None] = mapped_column(String(7), nullable=True)  # YYYY-MM
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        Enum(
            "pending", "paid", "partially_paid", "overdue", "waived",
            name="charge_status",
        ),
        default="pending",
    )
    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    lease: Mapped["Lease"] = relationship(back_populates="charges")  # noqa: F821
    payments: Mapped[list["Payment"]] = relationship(back_populates="charge")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    charge_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("charges.id"))
    tenant_id: Mapped[uuid.UUID] = mapped_column()  # denormalized
    payment_method_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payment_methods.id"))
    stripe_payment_intent_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    amount: Mapped[int] = mapped_column(Integer)  # cents
    status: Mapped[str] = mapped_column(
        Enum(
            "pending", "processing", "succeeded", "failed",
            "refunded", "deferred",
            name="payment_status",
        ),
        default="pending",
    )
    failure_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    charge: Mapped["Charge"] = relationship(back_populates="payments")
    payment_method: Mapped["PaymentMethod"] = relationship()


class PaymentMethod(Base):
    __tablename__ = "payment_methods"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    stripe_payment_method_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    type: Mapped[str] = mapped_column(
        Enum("ach", "card", "digital_wallet", name="payment_method_type")
    )
    last_four: Mapped[str] = mapped_column(String(4))
    bank_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    card_brand: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    fallback_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(
        Enum("active", "expired", "failed_verification", name="payment_method_status"),
        default="active",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="payment_methods")  # noqa: F821


class JournalEntry(Base):
    """Append-only double-entry accounting ledger.

    Every financial event creates a balanced debit+credit pair sharing
    the same reference_id. Entries are never updated or deleted —
    corrections use reversing entries.
    """

    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint(
            "reference_id", "entry_type", "account",
            name="uq_journal_ref_type_account",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    charge_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("charges.id"), nullable=True,
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payments.id"), nullable=True,
    )
    reference_id: Mapped[str] = mapped_column(String(255))
    entry_type: Mapped[str] = mapped_column(Enum("debit", "credit", name="entry_type"))
    account: Mapped[str] = mapped_column(
        Enum(
            "accounts_receivable", "cash", "revenue",
            "fee_income", "refund_expense",
            name="account_type",
        )
    )
    amount: Mapped[int] = mapped_column(Integer)  # cents, always positive
    balance_after: Mapped[int] = mapped_column(Integer)  # cents, running balance
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    description: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # APPEND-ONLY: no updated_at
