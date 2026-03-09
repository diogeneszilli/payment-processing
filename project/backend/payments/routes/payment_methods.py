import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.payments.models import PaymentMethod
from backend.payments.schemas import PaymentMethodCreate, PaymentMethodOut

router = APIRouter(prefix="/payment-methods", tags=["payment-methods"])


@router.get("/", response_model=list[PaymentMethodOut])
def list_payment_methods(
    tenant_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(PaymentMethod)
    if tenant_id:
        q = q.filter(PaymentMethod.tenant_id == tenant_id)
    return q.all()


@router.post("/", response_model=PaymentMethodOut, status_code=201)
def create_payment_method(payload: PaymentMethodCreate, db: Session = Depends(get_db)):
    pm = PaymentMethod(
        id=uuid.uuid4(),
        stripe_payment_method_id=f"pm_mock_{uuid.uuid4().hex[:12]}",
        **payload.model_dump(),
    )
    db.add(pm)
    db.commit()
    db.refresh(pm)
    return pm
