import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.leasing.models import Lease, Property, Tenant
from backend.payments.models import Charge, Payment, PaymentMethod
from backend.tasks.scheduled import (
    apply_late_fees,
    generate_rent_charges,
    process_autopay,
    retry_failed_payments,
)

router = APIRouter(prefix="/admin", tags=["admin"])


# ── Run actions ──────────────────────────────────────────


@router.post("/generate-rent-charges")
def trigger_generate_rent_charges():
    """Manually trigger rent charge generation."""
    return generate_rent_charges()


@router.post("/apply-late-fees")
def trigger_apply_late_fees():
    """Manually trigger late fee application."""
    return apply_late_fees()


@router.post("/retry-failed-payments")
def trigger_retry_failed_payments():
    """Manually trigger retry of failed payments."""
    return retry_failed_payments()


@router.post("/process-autopay")
def trigger_process_autopay():
    """Manually trigger autopay processing."""
    return process_autopay()


# ── Setup scenarios ──────────────────────────────────────


@router.post("/setup/rent-charges")
def setup_rent_charges(db: Session = Depends(get_db)):
    """Create conditions for 'Generate Rent Charges' to work.

    Creates a new lease (with rent_due_day = today) for an existing tenant,
    so 'Generate Rent Charges' will find it and create a charge.
    Never modifies or deletes existing data.
    """
    today = date.today()
    billing_period = today.strftime("%Y-%m")

    tenant = db.query(Tenant).first()
    if not tenant:
        return {"error": "No tenants found"}

    prop = Property(
        id=uuid.uuid4(),
        address=f"{100 + db.query(Property).count()} Setup St",
        city="Demo City",
        state="TX",
        zip="75001",
        market="DEMO",
        listed_rent=150000,
        status="occupied",
    )
    db.add(prop)
    db.flush()

    lease = Lease(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        property_id=prop.id,
        monthly_rent=prop.listed_rent,
        deposit_amount=prop.listed_rent,
        lease_start=today - timedelta(days=30),
        lease_end=today + timedelta(days=335),
        rent_due_day=today.day,
        grace_period_days=5,
        late_fee_amount=5000,
        autopay_enabled=False,
        status="active",
    )
    db.add(lease)
    db.commit()

    name = f"{tenant.first_name} {tenant.last_name}"
    return {
        "prepared": 1,
        "tenants": [name],
        "message": f"Created new lease for {name} at {prop.address} with rent_due_day={today.day}. "
                   f"Run 'Generate Rent Charges' to create {billing_period} charge.",
    }


@router.post("/setup/late-fees")
def setup_late_fees(db: Session = Depends(get_db)):
    """Create a pending rent charge dated 10 days ago for 'Apply Late Fees'."""
    today = date.today()
    overdue_date = today - timedelta(days=10)
    billing_period = overdue_date.strftime("%Y-%m")

    leases = db.query(Lease).filter(Lease.status == "active").all()

    created_for = []
    for lease in leases:
        idem_key = f"rent:{lease.id}:{billing_period}:latefee_setup:{uuid.uuid4().hex[:8]}"
        charge = Charge(
            id=uuid.uuid4(),
            lease_id=lease.id,
            type="rent",
            description=f"Rent for {billing_period} (setup)",
            amount=lease.monthly_rent,
            billing_period=billing_period,
            due_date=overdue_date,
            status="pending",
            idempotency_key=idem_key,
        )
        db.add(charge)

        tenant = db.query(Tenant).filter(Tenant.id == lease.tenant_id).first()
        if tenant:
            created_for.append(f"{tenant.first_name} {tenant.last_name}")
        break  # one is enough to demo

    db.commit()
    return {
        "created": len(created_for),
        "tenants": created_for,
        "due_date": str(overdue_date),
        "days_overdue": 10,
        "message": f"Created pending charge due {overdue_date} (10 days overdue, past 5-day grace). "
                   f"Run 'Apply Late Fees' to apply a $50 late fee.",
    }


@router.post("/setup/failed-payment")
def setup_failed_payment(db: Session = Depends(get_db)):
    """Create a recent failed payment for 'Retry Failed Payments'."""
    today = date.today()

    charge = (
        db.query(Charge)
        .filter(Charge.status.in_(["pending", "overdue"]))
        .first()
    )

    if not charge:
        lease = db.query(Lease).filter(Lease.status == "active").first()
        if not lease:
            return {"error": "No active leases found"}

        bp = today.strftime("%Y-%m")
        charge = Charge(
            id=uuid.uuid4(),
            lease_id=lease.id,
            type="rent",
            description=f"Rent for {bp} (setup)",
            amount=lease.monthly_rent,
            billing_period=bp,
            due_date=today,
            status="pending",
            idempotency_key=f"rent:{lease.id}:{bp}:retry_setup:{uuid.uuid4().hex[:8]}",
        )
        db.add(charge)
        db.flush()

    lease = db.query(Lease).filter(Lease.id == charge.lease_id).first()
    pm = (
        db.query(PaymentMethod)
        .filter(
            PaymentMethod.tenant_id == lease.tenant_id,
            PaymentMethod.is_default.is_(True),
        )
        .first()
    )

    if not pm:
        return {"error": "No default payment method found"}

    failed = Payment(
        id=uuid.uuid4(),
        charge_id=charge.id,
        tenant_id=lease.tenant_id,
        payment_method_id=pm.id,
        amount=charge.amount,
        status="failed",
        failure_code="insufficient_funds",
        failure_reason="Insufficient funds.",
        attempt_number=1,
        is_fallback=False,
        idempotency_key=f"pay:{charge.id}:setup:{uuid.uuid4().hex[:8]}",
        created_at=datetime.utcnow() - timedelta(hours=1),
    )
    db.add(failed)
    db.commit()

    tenant = db.query(Tenant).filter(Tenant.id == lease.tenant_id).first()
    name = f"{tenant.first_name} {tenant.last_name}" if tenant else "Unknown"

    return {
        "tenant": name,
        "charge_amount": charge.amount,
        "failure_reason": "Insufficient funds",
        "message": f"Created failed payment for {name} (attempt #1, 1h ago). "
                   f"Run 'Retry Failed Payments' to retry.",
    }


@router.post("/setup/autopay")
def setup_autopay(db: Session = Depends(get_db)):
    """Create conditions for 'Process Autopay' to work."""
    today = date.today()
    billing_period = today.strftime("%Y-%m")

    lease = db.query(Lease).filter(Lease.status == "active").first()
    if not lease:
        return {"error": "No active leases found"}

    lease.autopay_enabled = True
    lease.rent_due_day = today.day

    existing = (
        db.query(Charge)
        .filter(
            Charge.lease_id == lease.id,
            Charge.status == "pending",
        )
        .first()
    )

    if not existing:
        charge = Charge(
            id=uuid.uuid4(),
            lease_id=lease.id,
            type="rent",
            description=f"Rent for {billing_period} (setup)",
            amount=lease.monthly_rent,
            billing_period=billing_period,
            due_date=today,
            status="pending",
            idempotency_key=f"rent:{lease.id}:{billing_period}:autopay_setup:{uuid.uuid4().hex[:8]}",
        )
        db.add(charge)

    pm = (
        db.query(PaymentMethod)
        .filter(
            PaymentMethod.tenant_id == lease.tenant_id,
            PaymentMethod.is_default.is_(True),
            PaymentMethod.status == "active",
        )
        .first()
    )

    db.commit()

    tenant = db.query(Tenant).filter(Tenant.id == lease.tenant_id).first()
    name = f"{tenant.first_name} {tenant.last_name}" if tenant else "Unknown"

    return {
        "tenant": name,
        "autopay": True,
        "rent_due_day": today.day,
        "has_payment_method": pm is not None,
        "message": f"Enabled autopay for {name}, rent due day = {today.day}, "
                   f"pending charge ready. Run 'Process Autopay' to collect.",
    }
