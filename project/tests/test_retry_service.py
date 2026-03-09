"""Tests for backend.payments.services.retry — retry and fallback logic."""

from backend.payments.models import Payment
from backend.payments.services.payment import process_payment
from backend.payments.services.retry import retry_failed_payment


class TestRetryFailedPayment:
    def _make_failed_payment(self, db, mock_stripe, lease, charge, payment_method_ach, attempt=1):
        """Helper: create a failed payment."""
        mock_stripe.should_succeed = False
        payment = process_payment(
            db,
            charge_id=charge.id,
            payment_method_id=payment_method_ach.id,
            amount=charge.amount,
            idempotency_key=f"pay:retry-test-{attempt}",
            tenant_id=lease.tenant_id,
            attempt_number=attempt,
        )
        assert payment.status == "failed"
        return payment

    def test_retry_creates_new_attempt(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        failed = self._make_failed_payment(db, mock_stripe, lease, pending_charge, payment_method_ach, attempt=1)

        # Retry should succeed
        mock_stripe.should_succeed = True
        result = retry_failed_payment(db, failed=failed)

        assert result is not None
        assert result.status == "succeeded"
        assert result.attempt_number == 2
        assert result.id != failed.id

    def test_max_retries_tries_fallback(
        self, db, mock_stripe, lease, pending_charge, payment_method_ach, payment_method_card
    ):
        """After 3 attempts, falls back to the secondary payment method."""
        failed = self._make_failed_payment(db, mock_stripe, lease, pending_charge, payment_method_ach, attempt=3)

        # Fallback should succeed
        mock_stripe.should_succeed = True
        result = retry_failed_payment(db, failed=failed)

        assert result is not None
        assert result.status == "succeeded"
        assert result.is_fallback is True
        assert result.payment_method_id == payment_method_card.id

    def test_no_fallback_returns_none(self, db, mock_stripe, lease, pending_charge, payment_method_ach):
        """After max retries with no fallback method, returns None."""
        failed = self._make_failed_payment(db, mock_stripe, lease, pending_charge, payment_method_ach, attempt=3)

        # No fallback card fixture → no fallback available
        mock_stripe.should_succeed = True
        result = retry_failed_payment(db, failed=failed)

        assert result is None

    def test_retry_uses_charge_amount_not_payment_amount(
        self, db, mock_stripe, lease, pending_charge, payment_method_ach
    ):
        """Retry uses the original charge amount to avoid re-triggering
        deterministic failure amounts (e.g. amounts ending in 99)."""
        failed = self._make_failed_payment(db, mock_stripe, lease, pending_charge, payment_method_ach, attempt=1)

        mock_stripe.should_succeed = True
        result = retry_failed_payment(db, failed=failed)

        assert result.amount == pending_charge.amount
