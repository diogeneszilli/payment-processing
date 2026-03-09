import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    external_id: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        Enum("active", "inactive", "evicted", name="tenant_status"),
        default="active",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    leases: Mapped[list["Lease"]] = relationship(back_populates="tenant")
    payment_methods: Mapped[list["PaymentMethod"]] = relationship(  # noqa: F821
        back_populates="tenant",
    )


class Property(Base):
    __tablename__ = "properties"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    address: Mapped[str] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(2))
    zip: Mapped[str] = mapped_column(String(10))
    market: Mapped[str | None] = mapped_column(String(50), nullable=True)
    listed_rent: Mapped[int] = mapped_column(Integer)  # cents
    status: Mapped[str] = mapped_column(
        Enum("available", "occupied", "maintenance", name="property_status"),
        default="available",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    leases: Mapped[list["Lease"]] = relationship(back_populates="property")


class Lease(Base):
    __tablename__ = "leases"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    property_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("properties.id"))
    monthly_rent: Mapped[int] = mapped_column(Integer)  # cents
    deposit_amount: Mapped[int] = mapped_column(Integer)  # cents
    lease_start: Mapped[date] = mapped_column(Date)
    lease_end: Mapped[date] = mapped_column(Date)
    rent_due_day: Mapped[int] = mapped_column(Integer)  # 1-28
    grace_period_days: Mapped[int] = mapped_column(Integer, default=5)
    late_fee_amount: Mapped[int] = mapped_column(Integer)  # cents
    autopay_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(
        Enum("pending", "active", "expired", "terminated", name="lease_status"),
        default="pending",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="leases")
    property: Mapped["Property"] = relationship(back_populates="leases")
    charges: Mapped[list["Charge"]] = relationship(back_populates="lease")  # noqa: F821
