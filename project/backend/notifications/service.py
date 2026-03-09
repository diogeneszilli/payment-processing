import uuid

from sqlalchemy.orm import Session

from backend.notifications.models import Notification


def notify(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    type: str,
    title: str,
    message: str,
) -> Notification:
    n = Notification(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        type=type,
        title=title,
        message=message,
    )
    db.add(n)
    return n
