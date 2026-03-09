import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.audit.models import AuditLog
from backend.audit.schemas import AuditLogOut
from backend.database import get_db
from backend.leasing.models import Lease
from backend.payments.models import Charge, Payment

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/", response_model=list[AuditLogOut])
def list_audit_logs(
    tenant_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)

    if tenant_id:
        # Collect all resource IDs that belong to this tenant
        lease_ids = [
            str(lid)
            for (lid,) in db.query(Lease.id).filter(Lease.tenant_id == tenant_id)
        ]
        charge_ids = (
            [
                str(cid)
                for (cid,) in db.query(Charge.id).filter(
                    Charge.lease_id.in_([uuid.UUID(x) for x in lease_ids])
                )
            ]
            if lease_ids
            else []
        )
        payment_ids = [
            str(pid)
            for (pid,) in db.query(Payment.id).filter(Payment.tenant_id == tenant_id)
        ]
        all_ids = set(lease_ids + charge_ids + payment_ids + [str(tenant_id)])
        q = q.filter(AuditLog.resource_id.in_(all_ids))

    if resource_type:
        q = q.filter(AuditLog.resource_type == resource_type)
    if resource_id:
        q = q.filter(AuditLog.resource_id == resource_id)

    return q.order_by(AuditLog.created_at.desc()).limit(limit).all()
