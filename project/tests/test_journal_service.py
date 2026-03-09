"""Tests for backend.payments.services.journal — double-entry accounting."""

import uuid

from backend.payments.services.journal import (
    CREDIT_NORMAL_ACCOUNTS,
    DEBIT_NORMAL_ACCOUNTS,
    _adjust_balance,
    record_double_entry,
)
from tests.conftest import TENANT_ID


class TestAdjustBalance:
    """Balance direction follows accounting conventions."""

    def test_debit_normal_increases_on_debit(self):
        for account in DEBIT_NORMAL_ACCOUNTS:
            assert _adjust_balance(1000, account, "debit", 500) == 1500

    def test_debit_normal_decreases_on_credit(self):
        for account in DEBIT_NORMAL_ACCOUNTS:
            assert _adjust_balance(1000, account, "credit", 500) == 500

    def test_credit_normal_increases_on_credit(self):
        for account in CREDIT_NORMAL_ACCOUNTS:
            assert _adjust_balance(1000, account, "credit", 500) == 1500

    def test_credit_normal_decreases_on_debit(self):
        for account in CREDIT_NORMAL_ACCOUNTS:
            assert _adjust_balance(1000, account, "debit", 500) == 500


class TestRecordDoubleEntry:
    def test_creates_balanced_pair(self, db, tenant):
        debit, credit = record_double_entry(
            db,
            reference_id="test:1",
            debit_account="cash",
            credit_account="accounts_receivable",
            amount=100000,
            description="Test entry",
            tenant_id=tenant.id,
        )
        db.flush()

        assert debit.entry_type == "debit"
        assert debit.account == "cash"
        assert debit.amount == 100000

        assert credit.entry_type == "credit"
        assert credit.account == "accounts_receivable"
        assert credit.amount == 100000

    def test_running_balances_accumulate(self, db, tenant):
        """Successive entries update running balances correctly."""
        d1, c1 = record_double_entry(
            db,
            reference_id="test:1",
            debit_account="cash",
            credit_account="revenue",
            amount=100000,
            description="First",
            tenant_id=tenant.id,
        )
        db.flush()

        d2, c2 = record_double_entry(
            db,
            reference_id="test:2",
            debit_account="cash",
            credit_account="revenue",
            amount=50000,
            description="Second",
            tenant_id=tenant.id,
        )
        db.flush()

        # Cash (debit-normal): 100000 + 50000 = 150000
        assert d2.balance_after == 150000
        # Revenue (credit-normal): 100000 + 50000 = 150000
        assert c2.balance_after == 150000

    def test_reversal_decreases_balances(self, db, tenant):
        """A reversal (opposite debit/credit) reduces running balances."""
        # Initial charge: DR AR, CR revenue
        record_double_entry(
            db,
            reference_id="charge:1",
            debit_account="accounts_receivable",
            credit_account="revenue",
            amount=185000,
            description="Rent charge",
            tenant_id=tenant.id,
        )
        db.flush()

        # Waive: DR revenue, CR AR (reversal)
        d_rev, c_rev = record_double_entry(
            db,
            reference_id="waive:1",
            debit_account="revenue",
            credit_account="accounts_receivable",
            amount=185000,
            description="Charge waived",
            tenant_id=tenant.id,
        )
        db.flush()

        # Revenue: 185000 (credit) - 185000 (debit) = 0
        assert d_rev.balance_after == 0
        # AR: 185000 (debit) - 185000 (credit) = 0
        assert c_rev.balance_after == 0
