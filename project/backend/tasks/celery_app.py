from celery import Celery
from celery.schedules import crontab

from backend.config import settings

app = Celery("sfr3_payments", broker=settings.CELERY_BROKER_URL)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="US/Eastern",
    enable_utc=True,
)

app.conf.beat_schedule = {
    "generate-rent-charges": {
        "task": "backend.tasks.scheduled.generate_rent_charges",
        "schedule": crontab(hour=0, minute=0),  # midnight daily
    },
    "apply-late-fees": {
        "task": "backend.tasks.scheduled.apply_late_fees",
        "schedule": crontab(hour=1, minute=0),  # 1am daily
    },
    "retry-failed-payments": {
        "task": "backend.tasks.scheduled.retry_failed_payments",
        "schedule": crontab(hour="*/4", minute=0),  # every 4 hours
    },
    "process-autopay": {
        "task": "backend.tasks.scheduled.process_autopay",
        "schedule": crontab(hour=6, minute=0),  # 6am daily
    },
}

app.autodiscover_tasks(["backend.tasks"])
