import random
import uuid

from backend.providers.base import PaymentProvider, PaymentResult

# Configurable failure scenarios for demo/testing
FAILURE_RATE = 0.15  # 15% of payments fail
DECLINE_CODES = [
    ("card_declined", "Your card was declined."),
    ("insufficient_funds", "Insufficient funds."),
    ("expired_card", "Your card has expired."),
    ("processing_error", "An error occurred while processing your card."),
]


class MockStripeProvider(PaymentProvider):
    """Mock Stripe provider that simulates payment processing.

    Deterministic behavior based on amount:
      - amount ending in 99 -> always fails (for testing retry logic)
      - amount ending in 77 -> always succeeds
      - otherwise -> random based on FAILURE_RATE
    """

    def create_payment_intent(
        self,
        amount: int,
        currency: str,
        payment_method_id: str,
        idempotency_key: str,
    ) -> PaymentResult:
        # Deterministic test scenarios based on amount
        last_two = amount % 100
        if last_two == 99:
            code, msg = random.choice(DECLINE_CODES)
            return PaymentResult(
                success=False,
                error_code=code,
                error_message=msg,
            )
        if last_two == 77:
            return PaymentResult(
                success=True,
                payment_intent_id=f"pi_mock_{uuid.uuid4().hex[:16]}",
            )

        # Random failure based on configured rate
        if random.random() < FAILURE_RATE:
            code, msg = random.choice(DECLINE_CODES)
            return PaymentResult(
                success=False,
                error_code=code,
                error_message=msg,
            )

        return PaymentResult(
            success=True,
            payment_intent_id=f"pi_mock_{uuid.uuid4().hex[:16]}",
        )

    def refund_payment(
        self,
        payment_intent_id: str,
        amount: int | None = None,
    ) -> PaymentResult:
        # Refunds always succeed in mock
        return PaymentResult(
            success=True,
            payment_intent_id=payment_intent_id,
        )
