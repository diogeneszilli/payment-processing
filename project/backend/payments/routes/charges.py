import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.audit.service import log_event
from backend.database import get_db
from backend.leasing.models import Lease
from backend.notifications.service import notify
from backend.payments.models import Charge
from backend.payments.schemas import ChargeCreate, ChargeOut, PaymentPlanRequest
from backend.payments.services.journal import record_double_entry

router = APIRouter(prefix="/charges", tags=["charges"])


@router.get("/", response_model=list[ChargeOut])
def list_charges(
    lease_id: uuid.UUID | None = None,
    tenant_id: uuid.UUID | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(Charge)
    if tenant_id:
        lease_ids = [
            lid for (lid,) in db.query(Lease.id).filter(Lease.tenant_id == tenant_id).all()
        ]
        q = q.filter(Charge.lease_id.in_(lease_ids))
    elif lease_id:
        q = q.filter(Charge.lease_id == lease_id)
    if status:
        q = q.filter(Charge.status == status)
    return q.order_by(Charge.due_date.desc()).all()


@router.get("/{charge_id}", response_model=ChargeOut)
def get_charge(charge_id: uuid.UUID, db: Session = Depends(get_db)):
    charge = db.query(Charge).filter(Charge.id == charge_id).first()
    if not charge:
        raise HTTPException(status_code=404, detail="Charge not found")
    return charge


@router.post("/", response_model=ChargeOut, status_code=201)
def create_charge(payload: ChargeCreate, db: Session = Depends(get_db)):
    idem_key = payload.idempotency_key or f"manual:{uuid.uuid4()}"
    charge = Charge(
        id=uuid.uuid4(),
        lease_id=payload.lease_id,
        type=payload.type,
        description=payload.description,
        amount=payload.amount,
        billing_period=payload.billing_period,
        due_date=payload.due_date,
        idempotency_key=idem_key,
    )
    db.add(charge)
    db.commit()
    db.refresh(charge)
    return charge


@router.post("/{charge_id}/payment-plan", response_model=list[ChargeOut])
def create_payment_plan(
    charge_id: uuid.UUID,
    payload: PaymentPlanRequest,
    db: Session = Depends(get_db),
):
    """Split a charge into equal installments with staggered due dates."""
    charge = db.query(Charge).filter(Charge.id == charge_id).first()
    if not charge:
        raise HTTPException(status_code=404, detail="Charge not found")
    if charge.status not in ("pending", "overdue"):
        raise HTTPException(status_code=400, detail="Only pending/overdue charges can be split")
    if payload.installments < 2 or payload.installments > 12:
        raise HTTPException(status_code=400, detail="Installments must be between 2 and 12")

    lease = db.query(Lease).filter(Lease.id == charge.lease_id).one()

    # Calculate installment amounts (handle rounding)
    base_amount = charge.amount // payload.installments
    remainder = charge.amount - (base_amount * payload.installments)

    installments = []
    for i in range(payload.installments):
        amt = base_amount + (1 if i < remainder else 0)
        due = charge.due_date + timedelta(days=30 * i)
        inst = Charge(
            id=uuid.uuid4(),
            lease_id=charge.lease_id,
            type=charge.type,
            description=f"Installment {i+1}/{payload.installments} — {charge.description}",
            amount=amt,
            billing_period=charge.billing_period,
            due_date=due,
            status="pending",
            idempotency_key=f"plan:{charge.id}:{i+1}of{payload.installments}",
        )
        db.add(inst)
        installments.append(inst)

        record_double_entry(
            db,
            reference_id=f"charge:{inst.id}",
            debit_account="accounts_receivable",
            credit_account="revenue",
            amount=amt,
            description=f"Payment plan installment {i+1}/{payload.installments}",
            tenant_id=lease.tenant_id,
            charge_id=inst.id,
        )

    # Waive original charge and reverse its journal entry
    charge.status = "waived"
    record_double_entry(
        db,
        reference_id=f"waive:{charge.id}",
        debit_account="revenue",
        credit_account="accounts_receivable",
        amount=charge.amount,
        description=f"Original charge waived — converted to {payload.installments}-part payment plan",
        tenant_id=lease.tenant_id,
        charge_id=charge.id,
    )

    notify(
        db,
        tenant_id=lease.tenant_id,
        type="payment_plan",
        title="Payment Plan Created",
        message=f"Your charge of ${charge.amount/100:.2f} has been split into "
                f"{payload.installments} installments.",
    )

    log_event(
        db,
        actor_type="system",
        actor_id="payment_service",
        action="charge.payment_plan_created",
        resource_type="charge",
        resource_id=str(charge.id),
        changes={
            "installments": payload.installments,
            "original_amount": charge.amount,
        },
    )

    db.commit()
    for inst in installments:
        db.refresh(inst)
    return installments
