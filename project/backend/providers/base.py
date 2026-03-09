from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class PaymentResult:
    success: bool
    payment_intent_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    requires_action: bool = False


class PaymentProvider(ABC):
    @abstractmethod
    def create_payment_intent(
        self,
        amount: int,
        currency: str,
        payment_method_id: str,
        idempotency_key: str,
    ) -> PaymentResult:
        ...

    @abstractmethod
    def refund_payment(
        self,
        payment_intent_id: str,
        amount: int | None = None,
    ) -> PaymentResult:
        ...
