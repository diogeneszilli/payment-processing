"""Tests for backend.payments.services.charge — charge creation and late fees."""

from datetime import date, timedelta

from backend.payments.models import Charge, JournalEntry
from backend.payments.services.charge import create_late_fee, create_rent_charge


class TestCreateRentCharge:
    def test_creates_charge_with_journal_entries(self, db, lease):
        charge = create_rent_charge(
            db,
            lease=lease,
            billing_period="2026-03",
            due_date=date.today(),
        )

        assert charge is not None
        assert charge.type == "rent"
        assert charge.amount == 185000
        assert charge.status == "pending"
        assert charge.idempotency_key == f"rent:{lease.id}:2026-03"

        # Double-entry: DR accounts_receivable, CR revenue
        entries = db.query(JournalEntry).filter(JournalEntry.charge_id == charge.id).all()
        assert len(entries) == 2
        accounts = {e.account: e.entry_type for e in entries}
        assert accounts["accounts_receivable"] == "debit"
        assert accounts["revenue"] == "credit"

    def test_idempotent_same_period(self, db, lease):
        """Creating a rent charge for the same lease+period twice returns None."""
        first = create_rent_charge(db, lease=lease, billing_period="2026-03", due_date=date.today())
        db.flush()
        second = create_rent_charge(db, lease=lease, billing_period="2026-03", due_date=date.today())

        assert first is not None
        assert second is None

        count = db.query(Charge).filter(Charge.lease_id == lease.id, Charge.type == "rent").count()
        assert count == 1

    def test_different_periods_create_separate_charges(self, db, lease):
        c1 = create_rent_charge(db, lease=lease, billing_period="2026-03", due_date=date.today())
        db.flush()
        c2 = create_rent_charge(db, lease=lease, billing_period="2026-04", due_date=date.today() + timedelta(days=30))

        assert c1 is not None
        assert c2 is not None
        assert c1.id != c2.id


class TestCreateLateFee:
    def test_creates_late_fee(self, db, lease, pending_charge):
        fee = create_late_fee(db, lease=lease, charge=pending_charge)

        assert fee is not None
        assert fee.type == "late_fee"
        assert fee.amount == 5000  # $50 from lease fixture
        assert fee.status == "pending"
        assert fee.idempotency_key == f"late_fee:{pending_charge.id}"

        # Journal: DR accounts_receivable, CR fee_income
        entries = db.query(JournalEntry).filter(JournalEntry.charge_id == fee.id).all()
        assert len(entries) == 2
        accounts = {e.account: e.entry_type for e in entries}
        assert accounts["accounts_receivable"] == "debit"
        assert accounts["fee_income"] == "credit"

    def test_idempotent_per_charge(self, db, lease, pending_charge):
        """Only one late fee per overdue charge."""
        first = create_late_fee(db, lease=lease, charge=pending_charge)
        db.flush()
        second = create_late_fee(db, lease=lease, charge=pending_charge)

        assert first is not None
        assert second is None

        count = db.query(Charge).filter(Charge.type == "late_fee").count()
        assert count == 1
