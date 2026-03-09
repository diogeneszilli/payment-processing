import uuid
from datetime import datetime

import redis
from sqlalchemy.orm import Session

from backend.audit.service import log_event
from backend.config import settings
from backend.notifications.service import notify
from backend.payments.models import Charge, Payment, PaymentMethod
from backend.payments.services.journal import record_double_entry
from backend.providers.mock_stripe import MockStripeProvider

stripe = MockStripeProvider()
redis_client = redis.from_url(settings.REDIS_URL)

LOCK_TTL = 30  # seconds


def process_payment(
    db: Session,
    *,
    charge_id: uuid.UUID,
    payment_method_id: uuid.UUID,
    amount: int,
    idempotency_key: str,
    tenant_id: uuid.UUID,
    attempt_number: int = 1,
    is_fallback: bool = False,
) -> Payment | None:
    """Process a payment with distributed lock and idempotency.

    Returns None if the charge is already fully paid.
    """

    # 1. Check idempotency — return existing payment if already processed
    existing = db.query(Payment).filter(Payment.idempotency_key == idempotency_key).first()
    if existing:
        return existing

    # 2. Reject if charge is already fully paid
    charge = db.query(Charge).filter(Charge.id == charge_id).one()
    if charge.status == "paid":
        return None

    # 3. Acquire distributed lock (Redis SET NX EX)
    lock_key = f"payment_lock:{charge_id}"
    lock_acquired = redis_client.set(lock_key, str(uuid.uuid4()), nx=True, ex=LOCK_TTL)
    if not lock_acquired:
        raise RuntimeError("Payment already in progress for this charge")

    try:
        # 4. Re-check charge status inside the lock (another payment may have
        #    succeeded between our check above and acquiring the lock)
        db.refresh(charge)
        if charge.status == "paid":
            return None

        # 5. Create payment record in processing state
        payment = Payment(
            id=uuid.uuid4(),
            charge_id=charge_id,
            tenant_id=tenant_id,
            payment_method_id=payment_method_id,
            amount=amount,
            status="processing",
            attempt_number=attempt_number,
            is_fallback=is_fallback,
            idempotency_key=idempotency_key,
        )
        db.add(payment)
        db.flush()

        # 6. Call Stripe (mock)
        pm = db.query(PaymentMethod).filter(PaymentMethod.id == payment_method_id).one()
        result = stripe.create_payment_intent(
            amount=amount,
            currency="USD",
            payment_method_id=pm.stripe_payment_method_id or str(pm.id),
            idempotency_key=idempotency_key,
        )

        # 7. Update payment based on result
        if result.success:
            payment.status = "succeeded"
            payment.stripe_payment_intent_id = result.payment_intent_id
            if amount >= charge.amount:
                charge.status = "paid"
            else:
                charge.status = "partially_paid"

            # 8. Double-entry: debit cash, credit accounts_receivable
            record_double_entry(
                db,
                reference_id=f"payment:{payment.id}",
                debit_account="cash",
                credit_account="accounts_receivable",
                amount=amount,
                description=f"Payment received for charge {charge_id}",
                tenant_id=tenant_id,
                charge_id=charge_id,
                payment_id=payment.id,
            )
        else:
            payment.status = "failed"
            payment.failure_code = result.error_code
            payment.failure_reason = result.error_message

        # 9. Notification
        if result.success:
            notify(
                db,
                tenant_id=tenant_id,
                type="payment_succeeded",
                title="Payment Received",
                message=f"Payment of ${amount/100:.2f} was successfully processed.",
            )
        else:
            notify(
                db,
                tenant_id=tenant_id,
                type="payment_failed",
                title="Payment Failed",
                message=f"Payment of ${amount/100:.2f} failed: {result.error_message}. "
                        f"We will retry automatically.",
            )

        # 10. Audit log
        log_event(
            db,
            actor_type="system",
            actor_id="payment_service",
            action=f"payment.{payment.status}",
            resource_type="payment",
            resource_id=str(payment.id),
            changes={"amount": amount, "status": payment.status},
        )

        db.commit()
        return payment

    except Exception:
        db.rollback()
        raise
    finally:
        redis_client.delete(lock_key)
