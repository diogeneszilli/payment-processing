import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class TenantBase(BaseModel):
    external_id: str
    first_name: str
    last_name: str
    email: str
    phone: str | None = None


class TenantCreate(TenantBase):
    pass


class TenantOut(TenantBase):
    id: uuid.UUID
    stripe_customer_id: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PropertyBase(BaseModel):
    address: str
    city: str
    state: str
    zip: str
    market: str | None = None
    listed_rent: int  # cents


class PropertyCreate(PropertyBase):
    pass


class PropertyOut(PropertyBase):
    id: uuid.UUID
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LeaseBase(BaseModel):
    tenant_id: uuid.UUID
    property_id: uuid.UUID
    monthly_rent: int  # cents
    deposit_amount: int = 0
    lease_start: date
    lease_end: date
    rent_due_day: int = Field(default=1, ge=1, le=28)
    grace_period_days: int = 5
    late_fee_amount: int = 5000  # $50 default
    autopay_enabled: bool = False


class LeaseCreate(LeaseBase):
    pass


class LeaseOut(LeaseBase):
    id: uuid.UUID
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
