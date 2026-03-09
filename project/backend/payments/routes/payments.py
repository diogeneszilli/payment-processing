import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.leasing.models import Lease
from backend.payments.models import Charge, Payment
from backend.payments.schemas import PaymentCreate, PaymentOut, RefundRequest
from backend.payments.services import payment, refund

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("/", response_model=list[PaymentOut])
def list_payments(
    tenant_id: uuid.UUID | None = None,
    charge_id: uuid.UUID | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(Payment)
    if tenant_id:
        q = q.filter(Payment.tenant_id == tenant_id)
    if charge_id:
        q = q.filter(Payment.charge_id == charge_id)
    if status:
        q = q.filter(Payment.status == status)
    return q.order_by(Payment.created_at.desc()).all()


@router.get("/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: uuid.UUID, db: Session = Depends(get_db)):
    p = db.query(Payment).filter(Payment.id == payment_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Payment not found")
    return p


@router.post("/", response_model=PaymentOut, status_code=201)
def create_payment(payload: PaymentCreate, db: Session = Depends(get_db)):
    charge = db.query(Charge).filter(Charge.id == payload.charge_id).first()
    if not charge:
        raise HTTPException(status_code=404, detail="Charge not found")

    lease = db.query(Lease).filter(Lease.id == charge.lease_id).first()
    tenant_id = lease.tenant_id

    idem_key = payload.idempotency_key or f"pay:{uuid.uuid4()}"

    try:
        result = payment.process_payment(
            db,
            charge_id=payload.charge_id,
            payment_method_id=payload.payment_method_id,
            amount=payload.amount,
            idempotency_key=idem_key,
            tenant_id=tenant_id,
        )
        if result is None:
            raise HTTPException(status_code=400, detail="Charge is already paid")
        return result
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/{payment_id}/refund", response_model=PaymentOut)
def refund_payment(
    payment_id: uuid.UUID,
    payload: RefundRequest | None = None,
    db: Session = Depends(get_db),
):
    p = db.query(Payment).filter(Payment.id == payment_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Payment not found")
    if p.status != "succeeded":
        raise HTTPException(status_code=400, detail="Only succeeded payments can be refunded")

    try:
        result = refund.process_refund(
            db,
            payment=p,
            amount=payload.amount if payload else None,
        )
        db.commit()
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
