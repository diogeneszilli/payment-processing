import uuid
from datetime import datetime

from pydantic import BaseModel


class AuditLogOut(BaseModel):
    id: uuid.UUID
    actor_type: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    changes: dict | None
    ip_address: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
