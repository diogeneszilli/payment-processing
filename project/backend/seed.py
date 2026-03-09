"""Seed the database with sample data for demo purposes.

Each tenant is set up to demonstrate a specific admin action:

  Alice Johnson (Dallas, TX)
    - rent_due_day = TODAY  →  "Generate Rent Charges" creates her current-month charge
    - autopay_enabled = True  →  "Process Autopay" pays her pending charges automatically

  Bob Smith (Atlanta, GA)
    - Has a pending rent charge from 10 days ago (past the 5-day grace period)
    - "Apply Late Fees" marks it overdue and creates a $50 late fee

  Carol Williams (Phoenix, AZ)
    - Has a recent FAILED payment (attempt #1, within the 24h retry window)
    - "Retry Failed Payments" retries it (may succeed or use fallback card)

Demo flow:
  1. Generate Rent Charges  →  Alice gets a new charge for today
  2. Process Autopay        →  Alice's new charge is paid automatically
  3. Apply Late Fees        →  Bob's overdue charge gets a $50 late fee
  4. Retry Failed Payments  →  Carol's failed payment is retried
"""
import uuid
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from backend.database import SessionLocal
from backend.leasing.models import Lease, Property, Tenant
from backend.payments.models import Charge, Payment, PaymentMethod
from backend.payments.services.journal import record_double_entry

TENANTS = [
    {"first_name": "Alice", "last_name": "Johnson", "email": "alice@example.com", "external_id": "T-1001", "phone": "555-0101"},
    {"first_name": "Bob", "last_name": "Smith", "email": "bob@example.com", "external_id": "T-1002", "phone": "555-0102"},
    {"first_name": "Carol", "last_name": "Williams", "email": "carol@example.com", "external_id": "T-1003", "phone": "555-0103"},
]

PROPERTIES = [
    {"address": "123 Oak St", "city": "Dallas", "state": "TX", "zip": "75201", "market": "DFW", "listed_rent": 185000},
    {"address": "456 Maple Ave", "city": "Atlanta", "state": "GA", "zip": "30301", "market": "ATL", "listed_rent": 165000},
    {"address": "789 Pine Rd", "city": "Phoenix", "state": "AZ", "zip": "85001", "market": "PHX", "listed_rent": 155000},
]


def seed():
    db = SessionLocal()
    try:
        if db.query(Tenant).count() > 0:
            print("Database already seeded, skipping.")
            return

        today = date.today()

        # ── Tenants ──────────────────────────────────────────
        tenants = []
        for data in TENANTS:
            t = Tenant(id=uuid.uuid4(), **data)
            db.add(t)
            tenants.append(t)

        alice, bob, carol = tenants

        # ── Properties ───────────────────────────────────────
        properties = []
        for data in PROPERTIES:
            p = Property(id=uuid.uuid4(), **data, status="occupied")
            db.add(p)
            properties.append(p)

        db.flush()

        # ── Leases ───────────────────────────────────────────
        alice_lease = Lease(
            id=uuid.uuid4(),
            tenant_id=alice.id,
            property_id=properties[0].id,
            monthly_rent=properties[0].listed_rent,
            deposit_amount=properties[0].listed_rent,
            lease_start=today - timedelta(days=180),
            lease_end=today + timedelta(days=185),
            rent_due_day=today.day,
            grace_period_days=5,
            late_fee_amount=5000,
            autopay_enabled=True,
            status="active",
        )
        db.add(alice_lease)

        bob_lease = Lease(
            id=uuid.uuid4(),
            tenant_id=bob.id,
            property_id=properties[1].id,
            monthly_rent=properties[1].listed_rent,
            deposit_amount=properties[1].listed_rent,
            lease_start=today - timedelta(days=180),
            lease_end=today + timedelta(days=185),
            rent_due_day=1,
            grace_period_days=5,
            late_fee_amount=5000,
            autopay_enabled=False,
            status="active",
        )
        db.add(bob_lease)

        carol_lease = Lease(
            id=uuid.uuid4(),
            tenant_id=carol.id,
            property_id=properties[2].id,
            monthly_rent=properties[2].listed_rent,
            deposit_amount=properties[2].listed_rent,
            lease_start=today - timedelta(days=180),
            lease_end=today + timedelta(days=185),
            rent_due_day=1,
            grace_period_days=5,
            late_fee_amount=5000,
            autopay_enabled=False,
            status="active",
        )
        db.add(carol_lease)

        db.flush()

        # ── Payment Methods ──────────────────────────────────
        payment_methods = {}
        for i, tenant in enumerate(tenants):
            pm = PaymentMethod(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                stripe_payment_method_id=f"pm_mock_{uuid.uuid4().hex[:12]}",
                type="ach",
                last_four=str(1000 + i),
                bank_name="Chase",
                is_default=True,
                priority=1,
                fallback_enabled=False,
            )
            db.add(pm)
            payment_methods[tenant.id] = pm

            fb = PaymentMethod(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                stripe_payment_method_id=f"pm_mock_{uuid.uuid4().hex[:12]}",
                type="card",
                last_four=str(4000 + i),
                card_brand="Visa",
                is_default=False,
                priority=0,
                fallback_enabled=True,
            )
            db.add(fb)

        db.flush()

        # ── Helper: create a paid charge with journal entries ─
        def _add_paid_charge(lease, billing_period, due_date, tenant_id, pm_id):
            charge = Charge(
                id=uuid.uuid4(),
                lease_id=lease.id,
                type="rent",
                description=f"Rent for {billing_period}",
                amount=lease.monthly_rent,
                billing_period=billing_period,
                due_date=due_date,
                status="paid",
                idempotency_key=f"rent:{lease.id}:{billing_period}",
            )
            db.add(charge)
            db.flush()
            # Journal: charge created
            record_double_entry(
                db,
                reference_id=f"charge:{charge.id}",
                debit_account="accounts_receivable",
                credit_account="revenue",
                amount=charge.amount,
                description=f"Rent charge for {billing_period}",
                tenant_id=tenant_id,
                charge_id=charge.id,
            )
            # Journal: payment received
            pay = Payment(
                id=uuid.uuid4(),
                charge_id=charge.id,
                tenant_id=tenant_id,
                payment_method_id=pm_id,
                amount=charge.amount,
                status="succeeded",
                attempt_number=1,
                is_fallback=False,
                idempotency_key=f"pay:{charge.id}:seed",
            )
            db.add(pay)
            db.flush()
            record_double_entry(
                db,
                reference_id=f"payment:{pay.id}",
                debit_account="cash",
                credit_account="accounts_receivable",
                amount=pay.amount,
                description=f"Payment received for charge {charge.id}",
                tenant_id=tenant_id,
                charge_id=charge.id,
                payment_id=pay.id,
            )
            return charge

        # ── Charges ──────────────────────────────────────────

        # Alice: paid charges for past 2 months, NO current month
        for months_ago in [2, 1]:
            month_date = today.replace(day=1) - relativedelta(months=months_ago)
            billing_period = month_date.strftime("%Y-%m")
            _add_paid_charge(
                alice_lease, billing_period,
                month_date.replace(day=alice_lease.rent_due_day),
                alice.id, payment_methods[alice.id].id,
            )

        # Bob: paid charge for 2 months ago, OVERDUE charge from 10 days ago
        two_months_ago = today.replace(day=1) - relativedelta(months=2)
        bp_old = two_months_ago.strftime("%Y-%m")
        _add_paid_charge(
            bob_lease, bp_old,
            two_months_ago.replace(day=1),
            bob.id, payment_methods[bob.id].id,
        )

        overdue_due_date = today - timedelta(days=10)
        bp_overdue = overdue_due_date.strftime("%Y-%m")
        bob_overdue = Charge(
            id=uuid.uuid4(),
            lease_id=bob_lease.id,
            type="rent",
            description=f"Rent for {bp_overdue}",
            amount=bob_lease.monthly_rent,
            billing_period=bp_overdue,
            due_date=overdue_due_date,
            status="pending",
            idempotency_key=f"rent:{bob_lease.id}:{bp_overdue}",
        )
        db.add(bob_overdue)
        db.flush()
        # Journal: charge created (pending, no payment yet)
        record_double_entry(
            db,
            reference_id=f"charge:{bob_overdue.id}",
            debit_account="accounts_receivable",
            credit_account="revenue",
            amount=bob_overdue.amount,
            description=f"Rent charge for {bp_overdue}",
            tenant_id=bob.id,
            charge_id=bob_overdue.id,
        )

        # Carol: paid charge for 2 months ago, pending charge with FAILED payment
        bp_carol_old = two_months_ago.strftime("%Y-%m")
        _add_paid_charge(
            carol_lease, bp_carol_old,
            two_months_ago.replace(day=1),
            carol.id, payment_methods[carol.id].id,
        )

        bp_carol_current = today.strftime("%Y-%m")
        carol_current_charge = Charge(
            id=uuid.uuid4(),
            lease_id=carol_lease.id,
            type="rent",
            description=f"Rent for {bp_carol_current}",
            amount=carol_lease.monthly_rent,
            billing_period=bp_carol_current,
            due_date=today.replace(day=1),
            status="pending",
            idempotency_key=f"rent:{carol_lease.id}:{bp_carol_current}",
        )
        db.add(carol_current_charge)
        db.flush()
        # Journal: charge created (pending)
        record_double_entry(
            db,
            reference_id=f"charge:{carol_current_charge.id}",
            debit_account="accounts_receivable",
            credit_account="revenue",
            amount=carol_current_charge.amount,
            description=f"Rent charge for {bp_carol_current}",
            tenant_id=carol.id,
            charge_id=carol_current_charge.id,
        )

        # ── Failed Payment for Carol ─────────────────────────
        carol_pm = payment_methods[carol.id]
        failed_payment = Payment(
            id=uuid.uuid4(),
            charge_id=carol_current_charge.id,
            tenant_id=carol.id,
            payment_method_id=carol_pm.id,
            amount=carol_current_charge.amount,
            status="failed",
            failure_code="card_declined",
            failure_reason="Your card was declined.",
            attempt_number=1,
            is_fallback=False,
            idempotency_key=f"pay:{carol_current_charge.id}:attempt1",
            created_at=datetime.utcnow() - timedelta(hours=2),
        )
        db.add(failed_payment)

        db.commit()

        print("=" * 60)
        print("SEED DATA CREATED")
        print("=" * 60)
        print()
        print("  3 tenants, 3 properties, 3 leases, 6 payment methods")
        print()
        print(f"  Alice Johnson (Dallas, TX)")
        print(f"    - Autopay ON, rent due day = {today.day} (today)")
        print(f"    - 2 paid charges (past months)")
        print(f"    - NO current-month charge")
        print(f"    → 'Generate Rent Charges' creates her charge")
        print(f"    → 'Process Autopay' pays it automatically")
        print()
        print(f"  Bob Smith (Atlanta, GA)")
        print(f"    - 1 paid charge, 1 PENDING charge from {overdue_due_date}")
        print(f"    - {(today - overdue_due_date).days} days overdue (> 5-day grace)")
        print(f"    → 'Apply Late Fees' creates a $50 late fee")
        print()
        print(f"  Carol Williams (Phoenix, AZ)")
        print(f"    - 1 paid charge, 1 pending charge for {bp_carol_current}")
        print(f"    - 1 FAILED payment (attempt #1, 2h ago)")
        print(f"    → 'Retry Failed Payments' retries her payment")
        print()
        print("=" * 60)

    except Exception as e:
        db.rollback()
        print(f"Seed failed: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
