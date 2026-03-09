"""Shared test fixtures.

Uses an in-memory SQLite database with mocked Redis and Stripe provider
so tests run fast and without external dependencies.
"""

import uuid
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base
from backend.leasing.models import Lease, Property, Tenant
from backend.payments.models import Charge, PaymentMethod
from backend.providers.base import PaymentResult

# ---------------------------------------------------------------------------
# SQLite compatibility: JSONB → JSON
# ---------------------------------------------------------------------------
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


# ---------------------------------------------------------------------------
# Database engine & session
# ---------------------------------------------------------------------------

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


# Enable foreign keys on SQLite
@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSession = sessionmaker(bind=engine)


@pytest.fixture(autouse=True)
def _create_tables():
    """Create all tables before each test, drop after."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    """Provide a transactional database session that rolls back after each test."""
    session = TestingSession()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# ---------------------------------------------------------------------------
# Mock Redis
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def mock_redis():
    """Mock Redis for distributed lock and idempotency middleware."""
    fake = MagicMock()
    fake.set.return_value = True  # lock always acquired
    fake.get.return_value = None  # no cached idempotency
    fake.delete.return_value = True

    with patch("backend.payments.services.payment.redis_client", fake), \
         patch("backend.middleware.idempotency.redis_client", fake):
        yield fake


# ---------------------------------------------------------------------------
# Mock Stripe provider
# ---------------------------------------------------------------------------


class ControllableMockStripe:
    """A test-controllable Stripe mock. Defaults to success."""

    def __init__(self):
        self.should_succeed = True
        self.error_code = "card_declined"
        self.error_message = "Your card was declined."

    def create_payment_intent(self, amount, currency, payment_method_id, idempotency_key):
        if self.should_succeed:
            return PaymentResult(
                success=True,
                payment_intent_id=f"pi_test_{uuid.uuid4().hex[:12]}",
            )
        return PaymentResult(
            success=False,
            error_code=self.error_code,
            error_message=self.error_message,
        )

    def refund_payment(self, payment_intent_id, amount=None):
        return PaymentResult(success=True, payment_intent_id=payment_intent_id)


@pytest.fixture
def mock_stripe():
    """Inject a controllable mock Stripe provider into the payment service."""
    provider = ControllableMockStripe()
    with patch("backend.payments.services.payment.stripe", provider):
        yield provider


# ---------------------------------------------------------------------------
# Domain fixtures
# ---------------------------------------------------------------------------

TENANT_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
PROPERTY_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
LEASE_ID = uuid.UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
PM_ACH_ID = uuid.UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
PM_CARD_ID = uuid.UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


@pytest.fixture
def tenant(db: Session) -> Tenant:
    t = Tenant(
        id=TENANT_ID,
        first_name="Test",
        last_name="Tenant",
        email="test@example.com",
        status="active",
    )
    db.add(t)
    db.flush()
    return t


@pytest.fixture
def property_(db: Session) -> Property:
    p = Property(
        id=PROPERTY_ID,
        address="123 Test St",
        city="Dallas",
        state="TX",
        zip="75001",
        listed_rent=185000,
        status="occupied",
    )
    db.add(p)
    db.flush()
    return p


@pytest.fixture
def lease(db: Session, tenant: Tenant, property_: Property) -> Lease:
    l = Lease(
        id=LEASE_ID,
        tenant_id=tenant.id,
        property_id=property_.id,
        monthly_rent=185000,  # $1,850.00
        deposit_amount=185000,
        lease_start=date.today() - timedelta(days=180),
        lease_end=date.today() + timedelta(days=185),
        rent_due_day=date.today().day,
        grace_period_days=5,
        late_fee_amount=5000,  # $50.00
        autopay_enabled=False,
        status="active",
    )
    db.add(l)
    db.flush()
    return l


@pytest.fixture
def payment_method_ach(db: Session, tenant: Tenant) -> PaymentMethod:
    pm = PaymentMethod(
        id=PM_ACH_ID,
        tenant_id=tenant.id,
        type="ach",
        last_four="6789",
        bank_name="Test Bank",
        is_default=True,
        priority=1,
        fallback_enabled=False,
        status="active",
    )
    db.add(pm)
    db.flush()
    return pm


@pytest.fixture
def payment_method_card(db: Session, tenant: Tenant) -> PaymentMethod:
    pm = PaymentMethod(
        id=PM_CARD_ID,
        tenant_id=tenant.id,
        type="card",
        last_four="4242",
        card_brand="Visa",
        is_default=False,
        priority=0,
        fallback_enabled=True,
        status="active",
    )
    db.add(pm)
    db.flush()
    return pm


@pytest.fixture
def pending_charge(db: Session, lease: Lease) -> Charge:
    c = Charge(
        id=uuid.uuid4(),
        lease_id=lease.id,
        type="rent",
        description="Rent for 2026-03",
        amount=185000,
        billing_period="2026-03",
        due_date=date.today(),
        status="pending",
        idempotency_key=f"rent:{lease.id}:2026-03",
    )
    db.add(c)
    db.flush()
    return c
