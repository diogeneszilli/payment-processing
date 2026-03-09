import uuid
from datetime import date

from sqlalchemy.orm import Session

from backend.audit.service import log_event
from backend.leasing.models import Lease
from backend.notifications.service import notify
from backend.payments.models import Charge
from backend.payments.services.journal import record_double_entry


def create_rent_charge(
    db: Session,
    *,
    lease: Lease,
    billing_period: str,
    due_date: date,
) -> Charge | None:
    """Create a rent charge for a lease, idempotent by lease+period."""
    idem_key = f"rent:{lease.id}:{billing_period}"

    existing = db.query(Charge).filter(Charge.idempotency_key == idem_key).first()
    if existing:
        return None  # already created

    charge = Charge(
        id=uuid.uuid4(),
        lease_id=lease.id,
        type="rent",
        description=f"Rent for {billing_period}",
        amount=lease.monthly_rent,
        billing_period=billing_period,
        due_date=due_date,
        status="pending",
        idempotency_key=idem_key,
    )
    db.add(charge)

    # Double-entry: debit accounts_receivable, credit revenue
    record_double_entry(
        db,
        reference_id=f"charge:{charge.id}",
        debit_account="accounts_receivable",
        credit_account="revenue",
        amount=charge.amount,
        description=f"Rent charge for {billing_period}",
        tenant_id=lease.tenant_id,
        charge_id=charge.id,
    )

    log_event(
        db,
        actor_type="system",
        actor_id="charge_service",
        action="charge.created",
        resource_type="charge",
        resource_id=str(charge.id),
        changes={"amount": charge.amount, "type": "rent", "billing_period": billing_period},
    )

    return charge


def create_late_fee(
    db: Session,
    *,
    lease: Lease,
    charge: Charge,
) -> Charge | None:
    """Create a late fee charge for an overdue rent charge."""
    idem_key = f"late_fee:{charge.id}"

    existing = db.query(Charge).filter(Charge.idempotency_key == idem_key).first()
    if existing:
        return None

    late_fee = Charge(
        id=uuid.uuid4(),
        lease_id=lease.id,
        type="late_fee",
        description=f"Late fee for charge {charge.id}",
        amount=lease.late_fee_amount,
        billing_period=charge.billing_period,
        due_date=date.today(),
        status="pending",
        idempotency_key=idem_key,
    )
    db.add(late_fee)

    record_double_entry(
        db,
        reference_id=f"charge:{late_fee.id}",
        debit_account="accounts_receivable",
        credit_account="fee_income",
        amount=late_fee.amount,
        description="Late fee for overdue rent",
        tenant_id=lease.tenant_id,
        charge_id=late_fee.id,
    )

    notify(
        db,
        tenant_id=lease.tenant_id,
        type="late_fee",
        title="Late Fee Applied",
        message=f"A late fee of ${late_fee.amount/100:.2f} has been applied to your overdue rent.",
    )

    log_event(
        db,
        actor_type="system",
        actor_id="charge_service",
        action="charge.late_fee_created",
        resource_type="charge",
        resource_id=str(late_fee.id),
        changes={"amount": late_fee.amount, "parent_charge_id": str(charge.id)},
    )

    return late_fee
