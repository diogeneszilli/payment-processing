import uuid

from sqlalchemy.orm import Session

from backend.payments.models import JournalEntry


# Debit-normal accounts: balance increases on debit, decreases on credit.
# Credit-normal accounts: balance increases on credit, decreases on debit.
DEBIT_NORMAL_ACCOUNTS = {"accounts_receivable", "cash", "refund_expense"}
CREDIT_NORMAL_ACCOUNTS = {"revenue", "fee_income"}


def _get_balance(db: Session, account: str, tenant_id: uuid.UUID) -> int:
    """Get the latest balance for an account for a specific tenant."""
    last = (
        db.query(JournalEntry)
        .filter(
            JournalEntry.account == account,
            JournalEntry.tenant_id == tenant_id,
        )
        .order_by(JournalEntry.created_at.desc())
        .first()
    )
    return last.balance_after if last else 0


def _adjust_balance(current: int, account: str, entry_type: str, amount: int) -> int:
    """Calculate new balance respecting the account's natural side."""
    if account in DEBIT_NORMAL_ACCOUNTS:
        return current + amount if entry_type == "debit" else current - amount
    # Credit-normal accounts
    return current + amount if entry_type == "credit" else current - amount


def record_double_entry(
    db: Session,
    *,
    reference_id: str,
    debit_account: str,
    credit_account: str,
    amount: int,
    description: str,
    tenant_id: uuid.UUID,
    charge_id: uuid.UUID | None = None,
    payment_id: uuid.UUID | None = None,
) -> tuple[JournalEntry, JournalEntry]:
    """Record a double-entry pair (debit + credit) atomically."""
    debit_balance = _adjust_balance(
        _get_balance(db, debit_account, tenant_id), debit_account, "debit", amount
    )
    credit_balance = _adjust_balance(
        _get_balance(db, credit_account, tenant_id), credit_account, "credit", amount
    )

    debit = JournalEntry(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        charge_id=charge_id,
        payment_id=payment_id,
        reference_id=reference_id,
        entry_type="debit",
        account=debit_account,
        amount=amount,
        balance_after=debit_balance,
        description=description,
    )
    credit = JournalEntry(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        charge_id=charge_id,
        payment_id=payment_id,
        reference_id=reference_id,
        entry_type="credit",
        account=credit_account,
        amount=amount,
        balance_after=credit_balance,
        description=description,
    )
    db.add(debit)
    db.add(credit)
    return debit, credit
