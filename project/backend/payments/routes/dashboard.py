from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.leasing.models import Lease
from backend.payments.models import Charge, Payment
from backend.payments.schemas import ChargeBreakdown, DashboardStats, PaymentBreakdown

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/stats", response_model=DashboardStats)
def get_stats(db: Session = Depends(get_db)):
    # Charge breakdown by status
    charge_counts = (
        db.query(Charge.status, func.count())
        .group_by(Charge.status)
        .all()
    )
    charges = ChargeBreakdown(**{status: count for status, count in charge_counts})

    # Payment breakdown by status — only count failed payments whose charge
    # is still unpaid (pending/partially_paid/overdue) so resolved failures
    # don't inflate the count.
    payment_counts = (
        db.query(Payment.status, func.count())
        .filter(Payment.status != "failed")
        .group_by(Payment.status)
        .all()
    )
    unresolved_failed = (
        db.query(func.count())
        .select_from(Payment)
        .join(Charge, Payment.charge_id == Charge.id)
        .filter(
            Payment.status == "failed",
            Charge.status.in_(["pending", "partially_paid", "overdue"]),
        )
        .scalar()
    )
    payments = PaymentBreakdown(
        **{status: count for status, count in payment_counts},
        failed=unresolved_failed,
    )

    # Financial totals
    total_collected = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.status == "succeeded")
        .scalar()
    )
    total_outstanding = (
        db.query(func.coalesce(func.sum(Charge.amount), 0))
        .filter(Charge.status.in_(["pending", "partially_paid"]))
        .scalar()
    )
    total_overdue = (
        db.query(func.coalesce(func.sum(Charge.amount), 0))
        .filter(Charge.status == "overdue")
        .scalar()
    )
    all_charges_amount = (
        db.query(func.coalesce(func.sum(Charge.amount), 0)).scalar()
    )
    collection_rate = (total_collected / all_charges_amount * 100) if all_charges_amount else 0.0

    # Lease counts
    active_leases = db.query(Lease).filter(Lease.status == "active").count()
    autopay_leases = (
        db.query(Lease)
        .filter(Lease.status == "active", Lease.autopay_enabled.is_(True))
        .count()
    )

    return DashboardStats(
        total_collected=total_collected,
        total_outstanding=total_outstanding,
        total_overdue=total_overdue,
        collection_rate=round(collection_rate, 2),
        active_leases=active_leases,
        autopay_leases=autopay_leases,
        charges=charges,
        payments=payments,
    )
