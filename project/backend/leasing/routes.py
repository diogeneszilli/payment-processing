import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.leasing.models import Lease, Property, Tenant
from backend.leasing.schemas import (
    LeaseCreate,
    LeaseOut,
    PropertyCreate,
    PropertyOut,
    TenantCreate,
    TenantOut,
)

# ---------------------------------------------------------------------------
# Tenants
# ---------------------------------------------------------------------------

tenants_router = APIRouter(prefix="/tenants", tags=["tenants"])


@tenants_router.get("/", response_model=list[TenantOut])
def list_tenants(db: Session = Depends(get_db)):
    return db.query(Tenant).all()


@tenants_router.get("/{tenant_id}", response_model=TenantOut)
def get_tenant(tenant_id: uuid.UUID, db: Session = Depends(get_db)):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


@tenants_router.post("/", response_model=TenantOut, status_code=201)
def create_tenant(payload: TenantCreate, db: Session = Depends(get_db)):
    tenant = Tenant(id=uuid.uuid4(), **payload.model_dump())
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    return tenant


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

properties_router = APIRouter(prefix="/properties", tags=["properties"])


@properties_router.get("/", response_model=list[PropertyOut])
def list_properties(db: Session = Depends(get_db)):
    return db.query(Property).all()


@properties_router.get("/{property_id}", response_model=PropertyOut)
def get_property(property_id: uuid.UUID, db: Session = Depends(get_db)):
    prop = db.query(Property).filter(Property.id == property_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    return prop


@properties_router.post("/", response_model=PropertyOut, status_code=201)
def create_property(payload: PropertyCreate, db: Session = Depends(get_db)):
    prop = Property(id=uuid.uuid4(), **payload.model_dump())
    db.add(prop)
    db.commit()
    db.refresh(prop)
    return prop


# ---------------------------------------------------------------------------
# Leases
# ---------------------------------------------------------------------------

leases_router = APIRouter(prefix="/leases", tags=["leases"])


@leases_router.get("/", response_model=list[LeaseOut])
def list_leases(db: Session = Depends(get_db)):
    return db.query(Lease).all()


@leases_router.get("/{lease_id}", response_model=LeaseOut)
def get_lease(lease_id: uuid.UUID, db: Session = Depends(get_db)):
    lease = db.query(Lease).filter(Lease.id == lease_id).first()
    if not lease:
        raise HTTPException(status_code=404, detail="Lease not found")
    return lease


@leases_router.post("/", response_model=LeaseOut, status_code=201)
def create_lease(payload: LeaseCreate, db: Session = Depends(get_db)):
    lease = Lease(id=uuid.uuid4(), **payload.model_dump())
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return lease
