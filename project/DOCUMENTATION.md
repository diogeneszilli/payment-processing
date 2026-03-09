# SFR3 Payment Processing MVP — Architecture & Design

## Overview

A full-stack payment processing system for single-family rental (SFR) properties. Handles rent collection, payment failures with retry/fallback, late fees, partial payments, refunds, payment plans, and double-entry accounting — all demoable from a React dashboard.

**Stack:** Python/FastAPI + SQLAlchemy + PostgreSQL + Redis + Celery | React/TypeScript
**Infrastructure:** Docker Compose (6 services)

---

## Problem-Solving Approach

The challenge centers on a financial system where correctness is non-negotiable. My approach:

1. **Start with the data model** — designed tables around the real-world domain (tenants → leases → charges → payments) with clear ownership and lifecycle states.
2. **Build the payment pipeline first** — charge creation → payment processing → success/failure handling → journal recording. Every other feature (late fees, retries, refunds, payment plans) plugs into this pipeline.
3. **Make edge cases demoable** — seeded the database with three tenants, each pre-configured to demonstrate a specific scenario (autopay, late fees, retry logic), so the reviewer can walk through every code path from the UI.
4. **Layer in production concerns** — idempotency, distributed locking, double-entry accounting, and audit logging are not afterthoughts; they're woven into the payment pipeline because retrofitting them is harder than building them in.

---

## Architecture

```
┌─────────────┐     ┌──────────────────────────────────┐
│  React SPA  │────▶│  FastAPI (REST API)               │
│  :3000      │     │  - CORS middleware                │
└─────────────┘     │  - Idempotency middleware (Redis) │
                    │  - 11 route modules               │
                    └──────┬───────┬───────────────────┘
                           │       │
              ┌────────────┘       └────────────┐
              ▼                                 ▼
    ┌──────────────┐                  ┌──────────────┐
    │  PostgreSQL   │                  │  Redis        │
    │  - 9 tables   │                  │  - Locks      │
    │  - Journal    │                  │  - Idempotency│
    │  - Audit log  │                  │  - Celery     │
    └──────────────┘                  └──────┬───────┘
                                             │
                                    ┌────────┴────────┐
                                    │  Celery Worker   │
                                    │  + Beat Scheduler│
                                    │  - 4 tasks       │
                                    └─────────────────┘
```

### Services (Docker Compose)

| Service | Purpose | Port |
|---------|---------|------|
| `postgres` | Primary data store | 5432 |
| `redis` | Distributed locks, idempotency cache, Celery broker | 6380:6379 |
| `backend` | FastAPI application server | 8000 |
| `celery-worker` | Async task execution | - |
| `celery-beat` | Scheduled task triggers (crontab) | - |
| `frontend` | React SPA (dev server) | 3000 |

---

## Data Model

```
Tenant (1) ──▶ (N) Lease ──▶ (N) Charge ──▶ (N) Payment
  │                  │                           │
  │                  └──▶ Property               ├──▶ JournalEntry
  └──▶ (N) PaymentMethod                        └──▶ AuditLog
  └──▶ (N) Notification
```

### Key Design Decisions

- **Amounts in cents**: All monetary values stored as integers (cents) to avoid floating-point precision issues. `185000` = `$1,850.00`.
- **Idempotency keys**: Unique constraints on charges (`rent:{lease_id}:{period}`) and payments (`idempotency_key` column) prevent duplicate financial operations.
- **Denormalized tenant_id**: Present on `payments` and `journal_entries` to avoid multi-join queries. Slight denormalization is acceptable given the query patterns (tenant-scoped dashboards, per-tenant balance tracking).
- **Per-tenant journal balances**: `balance_after` on journal entries is scoped per tenant, so each tenant's ledger is self-contained and independently auditable.
- **Append-only audit log**: No `updated_at` column. Records are never modified. Actor, action, resource, and full change payload captured.
- **Account-aware balance calculation**: Debit-normal accounts (cash, accounts_receivable) increase on debit; credit-normal accounts (revenue, fee_income) increase on credit. Ensures balances follow standard accounting conventions.

### Tables

| Table | Purpose | Key Fields |
|-------|---------|------------|
| `tenants` | Resident accounts | external_id, email, status |
| `properties` | Rental units | address, city, state, listed_rent |
| `leases` | Tenant-property contracts | monthly_rent, rent_due_day, grace_period_days, autopay_enabled |
| `charges` | Billable items | type (rent/late_fee/etc), amount, due_date, status, billing_period |
| `payments` | Payment attempts | amount, status, attempt_number, is_fallback, failure_code |
| `payment_methods` | ACH/card on file | type, last_four, is_default, fallback_enabled, priority |
| `journal_entries` | Double-entry ledger | tenant_id, entry_type (debit/credit), account, amount, balance_after |
| `audit_log` | Immutable event trail | actor, action, resource, changes (JSON) |
| `notifications` | Tenant notifications | type, title, message, read |

---

## Payment Processing

### Lifecycle

```
Charge created (pending)
  └──▶ Payment initiated (processing)
       ├──▶ Stripe success → Payment (succeeded), Charge (paid)
       │    └──▶ Journal: DR cash / CR accounts_receivable
       │
       └──▶ Stripe failure → Payment (failed)
            └──▶ Retry task picks up (within 24h, max 3 attempts)
                 └──▶ All retries fail → Try fallback payment method
```

### Distributed Lock

Every payment acquires a Redis lock (`payment_lock:{charge_id}`) with a 30-second TTL before processing. This prevents:
- Double-charging from concurrent API calls
- Race conditions between autopay and manual payment
- Duplicate processing from Celery retries

### Idempotency (Two Layers)

1. **API-level**: Redis middleware caches POST/PUT responses by `Idempotency-Key` header for 24h. Identical requests return cached responses.
2. **DB-level**: Unique constraints on `charges.idempotency_key` and `payments.idempotency_key` prevent duplicate records even if Redis is unavailable.

### Mock Stripe Provider

Abstract `PaymentProvider` base class with `MockStripeProvider` implementation:
- Amount ending in `99` → always fails (deterministic testing)
- Amount ending in `77` → always succeeds (deterministic testing)
- Otherwise → 15% random failure rate

This allows swapping to real Stripe by implementing the same interface.

---

## Scheduled Tasks (Celery Beat)

| Task | Schedule | Description |
|------|----------|-------------|
| `generate_rent_charges` | Daily (midnight) | Creates charges for leases where `rent_due_day == today` |
| `apply_late_fees` | Daily (1 AM) | Marks overdue charges past grace period, creates $50 late fee |
| `retry_failed_payments` | Every 4 hours | Retries failed payments from last 24h (max 3 attempts + fallback) |
| `process_autopay` | Daily (6 AM) | Pays pending charges for autopay-enabled leases |

All four tasks are also exposed as admin endpoints for manual triggering during demos.

---

## Edge Cases & Failure Scenarios

### Partial Payments
- Payment amount can be less than charge amount
- Charge status transitions to `partially_paid`
- Multiple partial payments are tracked; charge becomes `paid` when sum >= amount

### Refunds
- `POST /payments/{id}/refund` reverses a succeeded payment
- Journal reversal: DR accounts_receivable / CR cash
- Charge status recalculated from remaining successful payments (paid → partially_paid → pending)
- Notification sent to tenant

### Payment Plans
- `POST /charges/{id}/payment-plan` splits a charge into N installments (2–12)
- Original charge is waived (with journal reversal: DR revenue / CR accounts_receivable)
- Each installment is a standalone charge with staggered due dates (30-day intervals)
- Installments can be paid individually, including partial payments

### Late Fees
- Grace period is configurable per lease (default: 5 days)
- Late fee amount is configurable per lease (default: $50)
- Idempotent: only one late fee per overdue charge (enforced via idempotency key `late_fee:{charge_id}`)

### Retry & Fallback Logic
- Failed payments retried up to 3 times within 24-hour window
- On max retries exhausted, falls back to secondary payment method (if `fallback_enabled`)
- Each retry/fallback generates a new idempotency key to prevent conflicts
- Retries use the original charge amount, not the failed payment amount, to avoid re-triggering deterministic test failures

### Concurrent Payment Protection
- Redis distributed lock prevents two payments on the same charge simultaneously
- Covers: manual pay + autopay race, duplicate form submissions, Celery retry overlap
- Lock has 30s TTL to auto-release on crash

### Double-Entry Accounting
Every financial event creates balanced debit/credit pairs with per-tenant running balances:

| Event | Debit | Credit |
|-------|-------|--------|
| Charge created | accounts_receivable | revenue |
| Late fee created | accounts_receivable | fee_income |
| Payment received | cash | accounts_receivable |
| Refund issued | accounts_receivable | cash |
| Charge waived (plan) | revenue | accounts_receivable |

Balance direction follows accounting conventions: debit-normal accounts (cash, AR) increase on debit; credit-normal accounts (revenue, fee_income) increase on credit.

### Notifications
Automated notifications created for:
- Payment succeeded / failed
- Late fee applied
- Refund issued
- Payment plan created

---

## Dashboard & Observability

The portfolio overview dashboard provides real-time operational visibility:

- **Financial metrics**: Collected, Outstanding, Overdue, Collection Rate
- **Charge breakdown**: counts by status (pending, paid, partially_paid, overdue, waived)
- **Payment breakdown**: counts by status (succeeded, failed, processing, refunded) — failed count only includes unresolved failures (charges still unpaid)
- **Lease breakdown**: active leases split by autopay vs manual

Dashboard auto-refreshes after every admin action.

---

## Trade-offs & Decisions

| Decision | Rationale |
|----------|-----------|
| **Double-entry journal in MVP** | Financial systems require auditability from day one; retrofitting a ledger is far harder than building it in. Per-tenant balances keep the journal useful for reconciliation. |
| **Redis for locks + idempotency** | Low-latency, atomic operations; industry standard for distributed locking. The two-layer idempotency (Redis cache + DB constraints) ensures correctness even during Redis outages. |
| **Celery Beat for scheduling** | Simple setup for MVP; production would run Beat as a single-task ECS service with a Redis-based leader lock to prevent duplicate scheduling. Tasks are also exposed as API endpoints for manual triggering. |
| **Mock Stripe with abstract interface** | Enables offline demo and deterministic testing. The `PaymentProvider` ABC means swapping to real Stripe requires implementing one class, no pipeline changes. |
| **SQLAlchemy ORM vs raw SQL** | ORM for developer velocity in MVP; raw SQL for performance-critical queries in production. |
| **Denormalized tenant_id** | On both payments and journal entries. Avoids expensive joins for the most common query pattern (tenant-scoped views). Worth the slight write overhead. |
| **Cents as integers** | Avoids floating-point errors; standard practice for financial systems. Display formatting handled at the API boundary via computed fields. |
| **Client-side pagination** | Sufficient for MVP data volumes; server-side pagination needed at scale. |
| **Inline styles in React** | Fast iteration for MVP; production would use CSS modules or styled-components. |
| **Single DB** | MVP simplicity; production would separate read replicas and consider event sourcing. |

---

## Demo Walkthrough

The seed data creates three tenants, each pre-configured for a specific scenario:

| Tenant | Scenario | Admin Action |
|--------|----------|--------------|
| **Alice Johnson** (Dallas, $1,850/mo) | Autopay enabled, rent due today, no current-month charge | Generate Rent Charges → Process Autopay |
| **Bob Smith** (Atlanta, $1,650/mo) | Pending charge 10 days overdue (past 5-day grace) | Apply Late Fees |
| **Carol Williams** (Phoenix, $1,550/mo) | Failed payment (attempt #1, 2h ago) | Retry Failed Payments |

Each tenant has 2 payment methods (default ACH + fallback Visa card). All paid charges include proper journal entries so balances are correct from the start.

**Recommended demo order:**
1. Review Portfolio Overview (dashboard stats)
2. Generate Rent Charges → Alice gets March charge
3. Process Autopay → Alice's charge paid automatically
4. Apply Late Fees → Bob's charge marked overdue + $50 late fee
5. Retry Failed Payments → Carol's payment retried (or falls back to card)
6. Select each tenant to inspect Charges, Payments, Journal, Notifications, and Audit Log

---

## Deployment Strategy

### Container Orchestration
- **Development**: Docker Compose (current setup)
- **Production**: ECS Fargate
  - Backend: 2+ replicas behind ALB with health checks
  - Celery workers: Auto-scaled based on queue depth
  - Beat: Single instance with leader election (Redis lock)

### Database
- **PostgreSQL on RDS** (Multi-AZ) with automated backups, point-in-time recovery
- Connection pooling via PgBouncer
- Read replicas for reporting queries

### Redis
- **ElastiCache Redis** (Multi-AZ) for locks, idempotency cache, Celery broker
- Cluster mode for horizontal scaling if needed

### CI/CD
- GitHub Actions: lint → test → build Docker images → push to ECR → deploy via ArgoCD/ECS
- Database migrations run as a pre-deploy step (Alembic)
- Blue/green deployments to avoid downtime

### Infrastructure as Code
- Terraform for AWS resources (RDS, ElastiCache, ECS, ALB, VPC)

---

## Monitoring Strategy

### Application Metrics
- **Payment success rate**: `succeeded / (succeeded + failed)` — alert if < 95%
- **Payment processing latency**: p50, p95, p99 — alert if p95 > 5s
- **Retry rate**: failed payments requiring retry — alert if > 10%
- **Queue depth**: Celery task backlog — alert if > 100

### Infrastructure Metrics
- CPU, memory, disk for all services
- PostgreSQL: connection count, query latency, replication lag
- Redis: memory usage, evictions, connection count

### Logging
- Structured JSON logs (Python `structlog`)
- Centralized in New Relic, CloudWatch Logs or ELK stack
- Correlation IDs for request tracing across services

### Alerting
- PagerDuty/OpsGenie integration for critical alerts
- Slack for warning-level notifications
- Dashboard: New Relic or Grafana with Prometheus metrics

### Financial Reconciliation
- Daily reconciliation job: compare journal entry totals against Stripe settlement reports
- Alert on any discrepancy > $0.01
- Monthly audit report generation from audit_log table

### Key SLIs/SLOs
| Metric | Target |
|--------|--------|
| Payment API availability | 99.95% |
| Payment processing latency (p95) | < 3 seconds |
| Payment success rate | > 97% |
| Data reconciliation accuracy | 100% |
