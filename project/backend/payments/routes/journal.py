import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.leasing.models import Lease
from backend.payments.models import Charge, JournalEntry, Payment
from backend.payments.schemas import JournalEntryOut

router = APIRouter(prefix="/journal", tags=["journal"])


@router.get("/", response_model=list[JournalEntryOut])
def list_journal_entries(
    account: str | None = None,
    tenant_id: uuid.UUID | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    q = db.query(JournalEntry)
    if account:
        q = q.filter(JournalEntry.account == account)
    if tenant_id:
        lease_ids = [
            lid for (lid,) in db.query(Lease.id).filter(Lease.tenant_id == tenant_id).all()
        ]
        charge_ids = [
            cid for (cid,) in db.query(Charge.id).filter(Charge.lease_id.in_(lease_ids)).all()
        ]
        payment_ids = [
            pid for (pid,) in db.query(Payment.id).filter(Payment.tenant_id == tenant_id).all()
        ]
        q = q.filter(
            (JournalEntry.charge_id.in_(charge_ids)) | (JournalEntry.payment_id.in_(payment_ids))
        )
    return q.order_by(JournalEntry.created_at.desc()).limit(limit).all()
