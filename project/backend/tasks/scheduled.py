import uuid
from datetime import date, datetime, timedelta

from backend.database import SessionLocal
from backend.leasing.models import Lease
from backend.payments.models import Charge, Payment, PaymentMethod
from backend.payments.services import charge, payment, retry
from backend.tasks.celery_app import app


@app.task(name="backend.tasks.scheduled.generate_rent_charges")
def generate_rent_charges():
    """Generate rent charges for all active leases on their due day."""
    db = SessionLocal()
    try:
        today = date.today()
        billing_period = today.strftime("%Y-%m")

        leases = (
            db.query(Lease)
            .filter(
                Lease.status == "active",
                Lease.rent_due_day == today.day,
            )
            .all()
        )

        created = 0
        for lease in leases:
            result = charge.create_rent_charge(
                db,
                lease=lease,
                billing_period=billing_period,
                due_date=today,
            )
            if result:
                created += 1

        db.commit()
        return {"created": created, "date": str(today)}
    finally:
        db.close()


@app.task(name="backend.tasks.scheduled.apply_late_fees")
def apply_late_fees():
    """Apply late fees to overdue charges past grace period."""
    db = SessionLocal()
    try:
        today = date.today()

        overdue_charges = (
            db.query(Charge)
            .join(Lease, Charge.lease_id == Lease.id)
            .filter(
                Charge.status.in_(["pending", "overdue"]),
                Charge.type == "rent",
                Charge.due_date < today,
            )
            .all()
        )

        applied = 0
        for c in overdue_charges:
            lease = db.query(Lease).filter(Lease.id == c.lease_id).one()
            days_overdue = (today - c.due_date).days

            if days_overdue > lease.grace_period_days:
                c.status = "overdue"
                fee = charge.create_late_fee(db, lease=lease, charge=c)
                if fee:
                    applied += 1

        db.commit()
        return {"late_fees_applied": applied, "date": str(today)}
    finally:
        db.close()


@app.task(name="backend.tasks.scheduled.retry_failed_payments")
def retry_failed_payments():
    """Retry recently failed payments."""
    db = SessionLocal()
    try:
        cutoff = datetime.utcnow() - timedelta(hours=24)

        failed = (
            db.query(Payment)
            .filter(
                Payment.status == "failed",
                Payment.created_at >= cutoff,
                Payment.attempt_number < 3,
            )
            .all()
        )

        retried = 0
        for p in failed:
            result = retry.retry_failed_payment(db, failed=p)
            if result:
                retried += 1

        return {"retried": retried}
    finally:
        db.close()


@app.task(name="backend.tasks.scheduled.process_autopay")
def process_autopay():
    """Process autopay for tenants with pending charges and autopay enabled."""
    db = SessionLocal()
    try:
        today = date.today()

        leases = (
            db.query(Lease)
            .filter(
                Lease.status == "active",
                Lease.autopay_enabled.is_(True),
                Lease.rent_due_day == today.day,
            )
            .all()
        )

        processed = 0
        for lease in leases:
            charges = (
                db.query(Charge)
                .filter(
                    Charge.lease_id == lease.id,
                    Charge.status == "pending",
                )
                .all()
            )

            pm = (
                db.query(PaymentMethod)
                .filter(
                    PaymentMethod.tenant_id == lease.tenant_id,
                    PaymentMethod.is_default.is_(True),
                    PaymentMethod.status == "active",
                )
                .first()
            )

            if not pm:
                continue

            for c in charges:
                idem_key = f"autopay:{c.id}:{today}"
                try:
                    payment.process_payment(
                        db,
                        charge_id=c.id,
                        payment_method_id=pm.id,
                        amount=c.amount,
                        idempotency_key=idem_key,
                        tenant_id=lease.tenant_id,
                    )
                    processed += 1
                except RuntimeError:
                    pass  # lock contention, skip

        return {"autopay_processed": processed, "date": str(today)}
    finally:
        db.close()
