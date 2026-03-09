# SFR3 Payment Processing — Project

Payment processing MVP for single-family rental properties. Rent collection, retry/fallback, late fees, partial payments, refunds, payment plans, and double-entry accounting. Source code, tests, and Docker setup for the payment processing MVP.

**Stack:** Python/FastAPI · PostgreSQL · Redis · Celery · React/TypeScript · Docker Compose

## Quick Start

```bash
make init    # builds containers, runs migrations, seeds demo data
```

Once running:
- **API (Swagger):** http://localhost:8000/docs
- **Frontend Dashboard:** http://localhost:3000
- **Health Check:** http://localhost:8000/health

## Makefile Commands

| Command | Description |
|---------|-------------|
| `make init` | Start all services, run migrations, seed demo data |
| `make up` | Start all services |
| `make down` | Stop all services |
| `make build` | Rebuild Docker images |
| `make migrate` | Run database migrations |
| `make migrate-create msg="description"` | Create a new migration |
| `make seed` | Load demo data |
| `make test` | Run tests (inside Docker) |
| `make test-local` | Run tests (local Python) |
| `make logs` | Tail all container logs |
| `make logs-backend` | Tail backend logs |
| `make logs-celery` | Tail Celery worker + beat logs |

## Running Tests

```bash
make test          # via Docker (recommended)
make test-local    # via local Python (requires dependencies installed)
```

30 tests covering the core payment pipeline:

| Test File | Coverage |
|-----------|----------|
| `test_payment_service.py` | Payment success, failure, idempotency, partial payments, lock contention |
| `test_charge_service.py` | Rent charge creation, late fees, idempotency |
| `test_refund_service.py` | Full refund, amount validation, charge status recalculation |
| `test_retry_service.py` | Retry logic, fallback to secondary payment method |
| `test_journal_service.py` | Double-entry accounting, balance direction, running balances |
| `test_payment_plan.py` | Installment splitting, rounding, staggered dates, journal consistency |

Tests use an in-memory SQLite database with mocked Redis and Stripe provider for fast, isolated execution.

## Environment Variables

See [`.env.example`](.env.example) for all configurable values. Docker Compose sets these automatically — you only need `.env` if running outside Docker.

## Demo Walkthrough

The seed data creates three tenants, each pre-configured for a specific scenario:

| Tenant | Scenario | Admin Action |
|--------|----------|--------------|
| **Alice Johnson** (Dallas, $1,850/mo) | Autopay enabled, rent due today | Generate Rent Charges → Process Autopay |
| **Bob Smith** (Atlanta, $1,650/mo) | Pending charge 10 days overdue | Apply Late Fees |
| **Carol Williams** (Phoenix, $1,550/mo) | Failed payment (attempt #1) | Retry Failed Payments |

**Recommended demo order:**
1. Review Portfolio Overview (dashboard stats)
2. Generate Rent Charges → Alice gets a new charge
3. Process Autopay → Alice's charge paid automatically
4. Apply Late Fees → Bob's charge marked overdue + $50 late fee
5. Retry Failed Payments → Carol's payment retried (or falls back to card)
6. Select each tenant to inspect Charges, Payments, Journal, Notifications, and Audit Log

## Project Structure

```
├── docker-compose.yml
├── Dockerfile
├── Makefile
├── DOCUMENTATION.md               ← implementation-level architecture & trade-offs
├── .env.example
├── backend/
│   ├── main.py                    ← FastAPI app, middleware, routers
│   ├── config.py                  ← environment settings
│   ├── database.py                ← SQLAlchemy engine & session
│   ├── seed.py                    ← demo data loader
│   ├── payments/
│   │   ├── models.py              ← Charge, Payment, PaymentMethod, JournalEntry
│   │   ├── schemas.py             ← Pydantic request/response schemas
│   │   ├── routes/                ← API endpoints (charges, payments, journal, dashboard)
│   │   └── services/              ← business logic (payment, charge, refund, retry, journal)
│   ├── leasing/
│   │   └── models.py              ← Tenant, Property, Lease
│   ├── providers/
│   │   ├── base.py                ← PaymentProvider ABC
│   │   └── mock_stripe.py         ← deterministic mock for demo/testing
│   ├── tasks/
│   │   ├── celery_app.py          ← Celery config & beat schedule
│   │   └── scheduled.py           ← 4 scheduled tasks
│   ├── middleware/
│   │   └── idempotency.py         ← Redis-based request deduplication
│   ├── audit/                     ← append-only audit log
│   └── notifications/             ← tenant notifications
├── frontend/
│   └── src/
│       ├── App.tsx                ← main dashboard with tabs
│       ├── api/client.ts          ← typed API client
│       └── components/            ← Dashboard, AdminPanel, ChargeList, etc.
├── alembic/                       ← database migrations
└── tests/                         ← pytest unit tests
```
