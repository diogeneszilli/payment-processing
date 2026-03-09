import uuid
from datetime import date, datetime

from pydantic import BaseModel, computed_field


def _cents_to_display(cents: int) -> str:
    """Convert cents integer to display string: 150000 → '$1,500.00'."""
    return f"${cents / 100:,.2f}"


# ---------------------------------------------------------------------------
# Charges
# ---------------------------------------------------------------------------


class ChargeBase(BaseModel):
    lease_id: uuid.UUID
    type: str = "rent"
    description: str
    amount: int  # cents
    billing_period: str | None = None  # YYYY-MM
    due_date: date


class ChargeCreate(ChargeBase):
    idempotency_key: str | None = None


class ChargeOut(ChargeBase):
    id: uuid.UUID
    status: str
    idempotency_key: str
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def amount_display(self) -> str:
        return _cents_to_display(self.amount)

    model_config = {"from_attributes": True}


class PaymentPlanRequest(BaseModel):
    installments: int = 3  # 2-12


# ---------------------------------------------------------------------------
# Payments
# ---------------------------------------------------------------------------


class RefundRequest(BaseModel):
    amount: int | None = None  # cents; None = full refund


class PaymentCreate(BaseModel):
    charge_id: uuid.UUID
    payment_method_id: uuid.UUID
    amount: int  # cents
    idempotency_key: str | None = None


class PaymentOut(BaseModel):
    id: uuid.UUID
    charge_id: uuid.UUID
    tenant_id: uuid.UUID
    payment_method_id: uuid.UUID
    stripe_payment_intent_id: str | None = None
    amount: int
    status: str
    failure_reason: str | None = None
    failure_code: str | None = None
    attempt_number: int
    is_fallback: bool
    idempotency_key: str
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def amount_display(self) -> str:
        return _cents_to_display(self.amount)

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Payment Methods
# ---------------------------------------------------------------------------


class PaymentMethodBase(BaseModel):
    tenant_id: uuid.UUID
    type: str  # ach, card, digital_wallet
    last_four: str
    bank_name: str | None = None
    card_brand: str | None = None
    is_default: bool = False
    priority: int = 0
    fallback_enabled: bool = False


class PaymentMethodCreate(PaymentMethodBase):
    pass


class PaymentMethodOut(PaymentMethodBase):
    id: uuid.UUID
    stripe_payment_method_id: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Journal Entries
# ---------------------------------------------------------------------------


class JournalEntryOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    charge_id: uuid.UUID | None
    payment_id: uuid.UUID | None
    reference_id: str
    entry_type: str
    account: str
    amount: int
    balance_after: int
    currency: str
    description: str
    created_at: datetime

    @computed_field
    @property
    def amount_display(self) -> str:
        return _cents_to_display(self.amount)

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


class ChargeBreakdown(BaseModel):
    pending: int = 0
    paid: int = 0
    partially_paid: int = 0
    overdue: int = 0
    waived: int = 0


class PaymentBreakdown(BaseModel):
    succeeded: int = 0
    failed: int = 0
    processing: int = 0
    refunded: int = 0


class DashboardStats(BaseModel):
    total_collected: int  # cents
    total_outstanding: int  # cents
    total_overdue: int  # cents
    collection_rate: float  # percentage
    active_leases: int
    autopay_leases: int
    charges: ChargeBreakdown
    payments: PaymentBreakdown

    @computed_field
    @property
    def total_collected_display(self) -> str:
        return _cents_to_display(self.total_collected)

    @computed_field
    @property
    def total_outstanding_display(self) -> str:
        return _cents_to_display(self.total_outstanding)

    @computed_field
    @property
    def total_overdue_display(self) -> str:
        return _cents_to_display(self.total_overdue)
