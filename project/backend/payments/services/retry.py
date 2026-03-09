import uuid

from sqlalchemy.orm import Session

from backend.payments.models import Charge, Payment, PaymentMethod
from backend.payments.services import payment

MAX_RETRIES = 3


def retry_failed_payment(db: Session, *, failed: Payment) -> Payment | None:
    """Retry a failed payment with exponential backoff logic.

    Uses the original charge amount (not the failed payment amount) to avoid
    retrying with a force-fail amount that always triggers mock Stripe decline.

    Returns the new payment attempt, or None if max retries exceeded or charge already paid.
    """
    # Skip if charge is already paid (e.g. another payment succeeded in the meantime)
    charge = db.query(Charge).filter(Charge.id == failed.charge_id).one()
    if charge.status == "paid":
        return None

    if failed.attempt_number >= MAX_RETRIES:
        return _try_fallback(db, failed=failed)
    new_idem_key = f"{failed.idempotency_key}:retry:{failed.attempt_number + 1}"

    return payment.process_payment(
        db,
        charge_id=failed.charge_id,
        payment_method_id=failed.payment_method_id,
        amount=charge.amount,
        idempotency_key=new_idem_key,
        tenant_id=failed.tenant_id,
        attempt_number=failed.attempt_number + 1,
    )


def _try_fallback(db: Session, *, failed: Payment) -> Payment | None:
    """Try fallback payment method if available."""
    fallback = (
        db.query(PaymentMethod)
        .filter(
            PaymentMethod.tenant_id == failed.tenant_id,
            PaymentMethod.id != failed.payment_method_id,
            PaymentMethod.fallback_enabled.is_(True),
            PaymentMethod.status == "active",
        )
        .order_by(PaymentMethod.priority.desc())
        .first()
    )

    if not fallback:
        return None

    charge = db.query(Charge).filter(Charge.id == failed.charge_id).one()
    new_idem_key = f"{failed.idempotency_key}:fallback:{fallback.id}"

    return payment.process_payment(
        db,
        charge_id=failed.charge_id,
        payment_method_id=fallback.id,
        amount=charge.amount,
        idempotency_key=new_idem_key,
        tenant_id=failed.tenant_id,
        attempt_number=1,
        is_fallback=True,
    )
