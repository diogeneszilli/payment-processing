from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.audit.service import log_event
from backend.notifications.service import notify
from backend.payments.models import Charge, Payment
from backend.payments.services.journal import record_double_entry


def process_refund(
    db: Session,
    *,
    payment: Payment,
    amount: int | None = None,
) -> Payment:
    """Refund a succeeded payment (full or partial).

    - Reverses journal entries (DR accounts_receivable / CR cash)
    - Updates payment status to 'refunded'
    - Recalculates charge status based on remaining paid amount
    - Creates notification and audit log
    """
    refund_amount = amount or payment.amount

    if refund_amount > payment.amount:
        raise ValueError("Refund amount exceeds payment amount")

    payment.status = "refunded"

    # Reverse journal entry
    record_double_entry(
        db,
        reference_id=f"refund:{payment.id}",
        debit_account="accounts_receivable",
        credit_account="cash",
        amount=refund_amount,
        description=f"Refund for payment {payment.id}",
        tenant_id=payment.tenant_id,
        charge_id=payment.charge_id,
        payment_id=payment.id,
    )

    # Recalculate charge status
    charge = db.query(Charge).filter(Charge.id == payment.charge_id).one()
    total_paid = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(
            Payment.charge_id == charge.id,
            Payment.status == "succeeded",
        )
        .scalar()
    )

    if total_paid >= charge.amount:
        charge.status = "paid"
    elif total_paid > 0:
        charge.status = "partially_paid"
    else:
        charge.status = "pending"

    notify(
        db,
        tenant_id=payment.tenant_id,
        type="refund",
        title="Refund Issued",
        message=f"A refund of ${refund_amount/100:.2f} has been issued to your account.",
    )

    log_event(
        db,
        actor_type="system",
        actor_id="payment_service",
        action="payment.refunded",
        resource_type="payment",
        resource_id=str(payment.id),
        changes={"refund_amount": refund_amount, "new_charge_status": charge.status},
    )

    return payment
