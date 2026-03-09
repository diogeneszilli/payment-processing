from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from backend.admin.routes import router as admin_router
from backend.audit.routes import router as audit_router
from backend.leasing.routes import leases_router, properties_router, tenants_router
from backend.middleware.idempotency import IdempotencyMiddleware
from backend.notifications.routes import router as notifications_router
from backend.payments.routes import (
    charges_router,
    dashboard_router,
    journal_router,
    payment_methods_router,
    payments_router,
)

app = FastAPI(
    title="SFR3 Payment Processing MVP",
    description="Rent collection and payment processing for single-family rental portfolio",
    version="0.1.0",
)

# CORS for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Idempotency middleware
app.add_middleware(IdempotencyMiddleware)

# Register routers
app.include_router(tenants_router, prefix="/api")
app.include_router(properties_router, prefix="/api")
app.include_router(leases_router, prefix="/api")
app.include_router(charges_router, prefix="/api")
app.include_router(payments_router, prefix="/api")
app.include_router(payment_methods_router, prefix="/api")
app.include_router(journal_router, prefix="/api")
app.include_router(audit_router, prefix="/api")
app.include_router(dashboard_router, prefix="/api")
app.include_router(notifications_router, prefix="/api")
app.include_router(admin_router, prefix="/api")


@app.get("/health")
def health():
    """Health check that verifies all service dependencies."""
    from backend.config import settings
    from backend.database import SessionLocal

    services = {}

    # API
    services["api"] = {"status": "ok"}

    # PostgreSQL
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        services["postgresql"] = {"status": "ok"}
    except Exception as e:
        services["postgresql"] = {"status": "error", "detail": str(e)}

    # Redis
    try:
        import redis as redis_lib

        r = redis_lib.from_url(settings.REDIS_URL)
        info = r.info(section="server")
        services["redis"] = {"status": "ok", "version": info.get("redis_version")}
    except Exception as e:
        services["redis"] = {"status": "error", "detail": str(e)}

    # Celery workers
    try:
        from backend.tasks.celery_app import app as celery_app

        inspect = celery_app.control.inspect(timeout=2)
        active = inspect.active()
        if active is not None:
            worker_count = len(active)
            services["celery_workers"] = {"status": "ok", "workers": worker_count}
        else:
            services["celery_workers"] = {"status": "unavailable", "workers": 0}
    except Exception as e:
        services["celery_workers"] = {"status": "error", "detail": str(e)}

    all_ok = all(s["status"] == "ok" for s in services.values())
    return {"status": "healthy" if all_ok else "degraded", "services": services}
