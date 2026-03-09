from backend.payments.routes.charges import router as charges_router
from backend.payments.routes.dashboard import router as dashboard_router
from backend.payments.routes.journal import router as journal_router
from backend.payments.routes.payment_methods import router as payment_methods_router
from backend.payments.routes.payments import router as payments_router

__all__ = [
    "charges_router",
    "dashboard_router",
    "journal_router",
    "payment_methods_router",
    "payments_router",
]
