"""Tests for backend.payments.services.payment — the core payment pipeline."""

import uuid

from backend.payments.models import Charge, JournalEntry, Payment
from backend.payments.services.payment import process_payment


class TestProcessPayment:
    """Payment processing: success, failure, idempotency, partial payments."""

    def test_successful_payment(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        payment = process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=pending_charge.amount,
            idempotency_key="pay:test-success",
            tenant_id=lease.tenant_id,
        )

        assert payment.status == "succeeded"
        assert payment.amount == 185000
        assert payment.stripe_payment_intent_id is not None

        # Charge should be marked paid
        charge = db.query(Charge).filter(Charge.id == pending_charge.id).one()
        assert charge.status == "paid"

        # Double-entry journal created (debit cash + credit AR)
        entries = db.query(JournalEntry).filter(JournalEntry.payment_id == payment.id).all()
        assert len(entries) == 2
        accounts = {e.account: e.entry_type for e in entries}
        assert accounts["cash"] == "debit"
        assert accounts["accounts_receivable"] == "credit"

    def test_failed_payment(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        mock_stripe.should_succeed = False

        payment = process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=pending_charge.amount,
            idempotency_key="pay:test-failure",
            tenant_id=lease.tenant_id,
        )

        assert payment.status == "failed"
        assert payment.failure_code == "card_declined"

        # Charge should remain pending
        charge = db.query(Charge).filter(Charge.id == pending_charge.id).one()
        assert charge.status == "pending"

        # No journal entries for failed payments
        entries = db.query(JournalEntry).filter(JournalEntry.payment_id == payment.id).all()
        assert len(entries) == 0

    def test_idempotent_payment(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        """Same idempotency key returns the existing payment without reprocessing."""
        idem_key = "pay:test-idempotent"

        first = process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=pending_charge.amount,
            idempotency_key=idem_key,
            tenant_id=lease.tenant_id,
        )
        second = process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=pending_charge.amount,
            idempotency_key=idem_key,
            tenant_id=lease.tenant_id,
        )

        assert first.id == second.id
        # Only one payment record should exist
        count = db.query(Payment).filter(Payment.idempotency_key == idem_key).count()
        assert count == 1

    def test_partial_payment(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        """Paying less than full amount marks charge as partially_paid."""
        payment = process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=100000,  # $1,000 of $1,850
            idempotency_key="pay:test-partial",
            tenant_id=lease.tenant_id,
        )

        assert payment.status == "succeeded"
        charge = db.query(Charge).filter(Charge.id == pending_charge.id).one()
        assert charge.status == "partially_paid"

    def test_lock_contention_raises(self, db, mock_redis, mock_stripe, lease, pending_charge, payment_method_ach):
        """When lock cannot be acquired, RuntimeError is raised."""
        mock_redis.set.return_value = False  # lock NOT acquired

        try:
            process_payment(
                db,
                charge_id=pending_charge.id,
                payment_method_id=payment_method_ach.id,
                amount=pending_charge.amount,
                idempotency_key="pay:test-lock",
                tenant_id=lease.tenant_id,
            )
            assert False, "Should have raised RuntimeError"
        except RuntimeError as e:
            assert "already in progress" in str(e)

    def test_already_paid_returns_none(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        """Attempting to pay an already-paid charge returns None."""
        # First payment succeeds
        process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=pending_charge.amount,
            idempotency_key="pay:test-first",
            tenant_id=lease.tenant_id,
        )

        # Second attempt against same charge returns None
        result = process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=pending_charge.amount,
            idempotency_key="pay:test-duplicate",
            tenant_id=lease.tenant_id,
        )
        assert result is None

    def test_optional_fields_recorded(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        """attempt_number and is_fallback are persisted correctly."""
        payment = process_payment(
            db,
            charge_id=pending_charge.id,
            payment_method_id=payment_method_ach.id,
            amount=pending_charge.amount,
            idempotency_key="pay:test-optional-fields",
            tenant_id=lease.tenant_id,
            attempt_number=2,
            is_fallback=True,
        )

        assert payment.attempt_number == 2
        assert payment.is_fallback is True
