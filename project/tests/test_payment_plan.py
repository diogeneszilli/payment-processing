"""Tests for payment plan splitting logic (charges route)."""

import uuid
from datetime import date, timedelta

from backend.payments.models import Charge, JournalEntry
from backend.payments.services.journal import record_double_entry


class TestPaymentPlanSplitting:
    """Test the payment plan installment calculation and journal reversal.

    Tests the core logic extracted from the charges route handler.
    """

    def _split_charge(self, db, lease, charge, installments):
        """Replicate the payment plan logic from the route handler."""
        base_amount = charge.amount // installments
        remainder = charge.amount - (base_amount * installments)

        results = []
        for i in range(installments):
            amt = base_amount + (1 if i < remainder else 0)
            due = charge.due_date + timedelta(days=30 * i)
            inst = Charge(
                id=uuid.uuid4(),
                lease_id=charge.lease_id,
                type=charge.type,
                description=f"Installment {i+1}/{installments} — {charge.description}",
                amount=amt,
                billing_period=charge.billing_period,
                due_date=due,
                status="pending",
                idempotency_key=f"plan:{charge.id}:{i+1}of{installments}",
            )
            db.add(inst)
            results.append(inst)

            record_double_entry(
                db,
                reference_id=f"charge:{inst.id}",
                debit_account="accounts_receivable",
                credit_account="revenue",
                amount=amt,
                description=f"Installment {i+1}/{installments}",
                tenant_id=lease.tenant_id,
                charge_id=inst.id,
            )

        # Waive original
        charge.status = "waived"
        record_double_entry(
            db,
            reference_id=f"waive:{charge.id}",
            debit_account="revenue",
            credit_account="accounts_receivable",
            amount=charge.amount,
            description=f"Original charge waived — {installments}-part plan",
            tenant_id=lease.tenant_id,
            charge_id=charge.id,
        )
        db.flush()
        return results

    def test_split_into_equal_installments(self, db, lease, pending_charge):
        installments = self._split_charge(db, lease, pending_charge, 3)

        assert len(installments) == 3
        total = sum(i.amount for i in installments)
        assert total == pending_charge.amount  # $1,850.00 = 185000 cents
        assert pending_charge.status == "waived"

    def test_handles_uneven_division(self, db, lease, pending_charge):
        """185000 / 7 = 26428 base, remainder = 185000 - 26428*7 = 4.
        First 4 installments get +1 cent."""
        installments = self._split_charge(db, lease, pending_charge, 7)

        total = sum(i.amount for i in installments)
        assert total == 185000
        # First (185000 % 7) = 4 installments get +1 cent
        assert installments[0].amount == 26429  # 26428 + 1
        assert installments[3].amount == 26429  # still in the remainder group
        assert installments[4].amount == 26428  # base amount

    def test_staggered_due_dates(self, db, lease, pending_charge):
        installments = self._split_charge(db, lease, pending_charge, 3)

        assert installments[0].due_date == pending_charge.due_date
        assert installments[1].due_date == pending_charge.due_date + timedelta(days=30)
        assert installments[2].due_date == pending_charge.due_date + timedelta(days=60)

    def test_journal_balances_net_zero(self, db, tenant, lease, pending_charge):
        """After waiving original and creating installments, AR/revenue should net to same as original."""
        # First, create the original charge's journal entry (like create_rent_charge does)
        record_double_entry(
            db,
            reference_id=f"charge:{pending_charge.id}",
            debit_account="accounts_receivable",
            credit_account="revenue",
            amount=pending_charge.amount,
            description="Original rent charge",
            tenant_id=lease.tenant_id,
            charge_id=pending_charge.id,
        )
        db.flush()

        # Split into 3 installments (waives original, creates 3 new)
        self._split_charge(db, lease, pending_charge, 3)

        # Net AR and revenue should still equal the original amount
        # Original: +185000 AR, +185000 revenue
        # Waive: -185000 AR, -185000 revenue
        # 3 installments: +185000 AR, +185000 revenue
        # Net: 185000 AR, 185000 revenue
        entries = db.query(JournalEntry).filter(JournalEntry.tenant_id == tenant.id).all()
        ar_entries = [e for e in entries if e.account == "accounts_receivable"]
        last_ar = sorted(ar_entries, key=lambda e: e.created_at)[-1]
        assert last_ar.balance_after == 185000
