"""Tests for backend.payments.services.refund — refund logic."""

import pytest

from backend.payments.models import Charge, JournalEntry, Payment
from backend.payments.services.payment import process_payment
from backend.payments.services.refund import process_refund


class TestProcessRefund:
    def _make_succeeded_payment(self, db, mock_stripe, lease, charge, payment_method_ach, amount=None):
        """Helper: create a succeeded payment against a charge."""
        return process_payment(
            db,
            charge_id=charge.id,
            payment_method_id=payment_method_ach.id,
            amount=amount or charge.amount,
            idempotency_key=f"pay:refund-test-{charge.id}",
            tenant_id=lease.tenant_id,
        )

    def test_full_refund(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        payment = self._make_succeeded_payment(db, mock_stripe, lease, pending_charge, payment_method_ach)
        assert payment.status == "succeeded"

        refunded = process_refund(db, payment=payment)

        assert refunded.status == "refunded"

        # Charge reverts to pending (no remaining paid amount)
        charge = db.query(Charge).filter(Charge.id == pending_charge.id).one()
        assert charge.status == "pending"

        # Refund journal entries: DR accounts_receivable, CR cash
        refund_entries = (
            db.query(JournalEntry)
            .filter(JournalEntry.reference_id == f"refund:{payment.id}")
            .all()
        )
        assert len(refund_entries) == 2
        accounts = {e.account: e.entry_type for e in refund_entries}
        assert accounts["accounts_receivable"] == "debit"
        assert accounts["cash"] == "credit"

    def test_refund_exceeds_amount_raises(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        payment = self._make_succeeded_payment(db, mock_stripe, lease, pending_charge, payment_method_ach)

        with pytest.raises(ValueError, match="exceeds"):
            process_refund(db, payment=payment, amount=payment.amount + 1)

    def test_refund_recalculates_charge_status(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        """After refunding the only payment, charge goes back to pending."""
        payment = self._make_succeeded_payment(db, mock_stripe, lease, pending_charge, payment_method_ach)

        charge = db.query(Charge).filter(Charge.id == pending_charge.id).one()
        assert charge.status == "paid"

        process_refund(db, payment=payment)

        # process_refund modifies the charge in-session (commit is caller's responsibility)
        assert charge.status == "pending"
