# SFR3 Payment System — Technical Design Document

## 1. Overview

SFR3 manages 10,500+ single-family rental homes across 20 states, collecting over $150M annually in rent. This document describes the architecture and design of a production-ready payment system to handle:

- Initial deposits (holding fees before move-in)
- Monthly rent collection from 10,000+ residents
- Ancillary charges (late fees, utilities, recurring charges, one-time charges)
- Multiple payment methods (ACH, credit/debit cards, digital wallets)
- Payment failures, retries, chargebacks, and disputes

**Key numbers:**
- ~$12.5M/month in rent collection
- ~$1,190 average monthly rent
- ~10,000 payments on peak days (1st and 15th of month)

---

## 2. System Architecture

### 2.1 High-Level Architecture

See `architecture-diagram.excalidraw` for the full diagram. The system is organized into 4 independently deployable backend services and 2 frontend applications, communicating through Kafka as the event backbone and Celery for time-based scheduling. The architecture evolved through deliberate iteration — each service boundary was drawn, questioned, and redrawn based on trade-off analysis.

### 2.2 Architecture Decisions

6 repositories, 8 processes, 3 databases. The architecture didn't start here — it evolved through a series of design decisions, each driven by a specific problem.

```
Backend (Python):
  leasing           → 1 process  (FastAPI server)                        → leasing DB
  payments          → 4 processes (API, consumer, beat, worker)           → payments DB
  payment-providers → 1 process  (FastAPI server)                        → no DB (stateless)
  notifications     → 1 process  (Kafka consumer)                        → notifications DB

Frontend (TypeScript/React):
  portal            → portal.sfr3.com    (tenants)
  admin-dashboard   → admin.sfr3.com     (property managers)
```

#### How the architecture evolved

**Started with 5 repos:** `property-mgmt`, `payments`, `payment-processor`, `notifications`, `frontend`.

**Merged payment-processor into payments.** The payment-processor was a separate Kafka consumer that called Stripe and published results back, creating a circular dependency: payments → Kafka → payment-processor → Kafka → payments. Merging it as a consumer process within the payments repo eliminated the circular dependency.

**Extracted payment-providers as a stateless gateway.** Stripe webhooks need a fast, dedicated endpoint. Sharing resources with business logic risked Stripe's 20-second timeout. payment-providers was extracted as a stateless service — the reasoning is detailed in Section 2.3.

**Renamed property-mgmt to leasing.** "Property management" is too broad — the service manages tenants, properties, and leases, not maintenance or inspections.

**Combined resident and prospective tenant portals.** Same person at different stages. One portal with progressive features based on lease status.

**Separated portal and admin-dashboard.** Different users, different deploy cadence, different blast radius.

#### Why not a monolith

At 10,500 homes and 4 backend services, we're not deeply microservice-oriented. But a monolith has problems at this scale:

1. **Deployment coupling** — a notification template change requires redeploying the payment pipeline. Risk of unintended side effects.
2. **Scaling mismatch** — payment API needs to scale on the 1st/15th. Leasing has steady load. Notifications burst when 10,000 emails go out. A monolith scales everything together.
3. **Failure domains** — a memory leak in the notification renderer crashes the payment API. Service separation contains failures.
4. **Team boundaries** — the person adding a new email template doesn't need to understand circuit breaker logic.

But we're not going overboard: 4 backend services, not 20. The payments service has 4 processes in one repo, not 4 separate repos. No service mesh, no API gateway (just ALB), no distributed tracing infrastructure beyond New Relic. Complexity is added only when scale demands it.

#### Why not more services

We explicitly decided NOT to create separate services for:

- **Reconciliation** — reads and writes the same tables as payments (payments, journal_entries, reconciliation_reports). A separate service would either share the database (defeating service boundaries) or require cross-service API calls for batch operations joining thousands of rows (slow and fragile). It's a Celery worker in the payments repo — same codebase, same database, same domain.
- **Scheduler** — Celery Beat is a process in the payments repo. It schedules tasks that payments workers execute. Separating it would mean a service that only publishes schedule triggers — too thin to justify its own repo, deploy pipeline, and monitoring.
- **Ledger/accounting** — journal entries are part of the payments domain. Every payment operation creates journal entries in the same database transaction. Extracting a ledger service would mean distributed transactions (2-phase commit) or eventual consistency on financial data — both unacceptable for a system where the ledger must always balance.

### 2.3 Services

#### Backend (Python)

| Repo | Process | Responsibility |
|------|---------|---------------|
| `leasing` | FastAPI server | CRUD for tenants, properties, leases. Publishes domain events to Kafka. |
| `payments` | FastAPI server | REST API for charges, payments, refunds, payment methods, payment history |
| `payments` | Kafka consumer | Processes provider events, updates payment/charge status, creates journal entries |
| `payments` | Celery Beat | Schedules charge generation, reminders, late fee checks, retry triggers |
| `payments` | Celery worker | Reconciliation (daily ledger vs Stripe matching) |
| `payment-providers` | FastAPI server | Receives Stripe/Plaid webhooks (direct endpoint, not through ALB). Outbound API calls to Stripe/Plaid. Stateless, no database. |
| `notifications` | Kafka consumer | Consumes notification events, sends email (SendGrid) and SMS (Twilio). |

**leasing** is separate because leasing and payments are different business domains with different change rates. Lease terms change when a lease renews (annually). Payment logic changes when we add payment methods, change retry strategies, or add charge types. The leasing service owns tenant and lease data — other services access it through the API, ensuring one source of truth for "what is this tenant's monthly rent?" The payments service calls the leasing API (not a local cache) to fetch lease terms before creating charges — payments always works with the latest data, because delayed charges are recoverable, wrong charges are not. If the leasing API goes down, payment processing continues — Celery retries the lease data fetch. If it were one service, a bad lease endpoint could take down the payment API. **Trade-off accepted:** cross-service dependency. Mitigated with Celery retries and API version checks.

**payments** has 4 processes in one repo — not 4 separate services — because they're the same financial domain sharing the same database. The Kafka consumer is a separate process because it's a long-running poller with a different execution model than FastAPI; if the consumer crashes, tenants can still make on-demand payments through the API. One consumer handles all 3 topics because at ~10,000 events/peak day, separate consumers would mean 3 more ECS tasks, health checks, and log streams without meaningful benefit — if one topic bottlenecks, we add consumer instances within the same consumer group. The Celery worker runs reconciliation separately because it takes 1-5 minutes and would block HTTP requests. Payment methods live in this service (not a separate one) because every payment requires looking up the default method, checking fallback priority, and verifying the method is active — a cross-service call for every payment would add latency and a failure point.

**payment-providers** exists for webhook reliability and blast radius isolation. Stripe webhooks have a 20-second timeout — if the endpoint shares resources with business logic, a slow DB query causes Stripe to timeout and retry. payment-providers does exactly 3 things: verify Stripe signature, publish to Kafka, return 200. Takes < 100ms. No database, no business logic, no contention. If payment-providers crashes, Stripe webhooks fail but the rest of the system keeps running — on-demand payments still work, and ECS restarts the container in seconds. If the payments API crashes, webhook reception still works — events queue in Kafka for when the consumer recovers. We considered making this just an endpoint in the payments API, but on the 1st of the month the payments API handles 10,000+ tenant requests — adding webhook traffic increases contention, and a deadlocked DB connection could block webhooks. **Trade-off accepted:** extra service to deploy and monitor. Mitigated by its simplicity — ~200 lines of code, no database, no dependencies beyond Kafka.

**notifications** is separate for domain separation and failure isolation. Sending email is not a payment operation — the payments team shouldn't need to understand SendGrid templates or email deliverability to deploy a payment fix. If SendGrid goes down, notifications fail but payments still process; without separation, a SendGrid outage could block the payment processing pipeline. It's a Kafka consumer (not an API) because notifications are always async — nobody waits for a confirmation email to send. **Trade-off accepted:** separate database for a single table. The alternative is storing notifications in the payments database, coupling the services at the data layer.

#### Frontend (TypeScript / React)

| Repo | App | URL | Users |
|------|-----|-----|-------|
| `portal` | Tenant Portal | portal.sfr3.com | Prospective and active tenants — apply, deposit, pay rent, autopay, payment methods |
| `admin-dashboard` | Admin Dashboard | admin.sfr3.com | Property managers — tenants, properties, leases, charges, disputes, reports |

Two repos because: different users, different auth (admin requires MFA), different deploy cadence, different blast radius. Shared UI code (Stripe Elements wrapper, amount formatter) is ~70 lines — duplicated rather than maintaining a shared package.

### 2.4 Service Communication

**Synchronous (HTTP)** for operations needing instant feedback:
```
portal → ALB → Payment API        (on-demand payments)
portal → ALB → Leasing API        (lease status, tenant info)
admin  → ALB → Leasing + Payment APIs
Payment API → Payment Providers    (on-demand Stripe calls, internal, no ALB)
Payment API → Leasing API          (lease data with version check, internal)
```

**Asynchronous (Kafka)** for operations where the result doesn't need to reach the user immediately:
```
Leasing → lease-events → Payments Consumer
Payments API → charge-events → Payments Consumer, Notifications
Payments Consumer → payment-events → Notifications
Payment Providers → provider-events → Payments Consumer
Payments Consumer → notification-events → Notifications
```

Kafka enables fan-out (one event, multiple consumers), ordering guarantees (partitioned by lease_id or tenant_id), and durability (if a consumer is down, events queue until it recovers).

### 2.5 Kafka Topics

| Topic | Producers | Consumers | Partitioned By |
|-------|-----------|-----------|---------------|
| `lease-events` | leasing | payments | lease_id |
| `charge-events` | payments | payments, notifications | lease_id |
| `payment-events` | payments | payments, notifications | tenant_id |
| `provider-events` | payment-providers | payments | event_id |
| `notification-events` | payments | notifications | tenant_id |

### 2.6 Event Flows

#### Scheduled Rent Collection (Autopay)
```
Celery Beat (due date trigger)
  -> payments API creates charge
  -> publishes charge.created to charge-events
  -> payments Kafka consumer picks up
  -> calls payment-providers to charge via Stripe
  -> Stripe processes payment
  -> Stripe sends webhook to payment-providers
  -> payment-providers publishes to provider-events
  -> payments Kafka consumer picks up
  -> updates payment status, creates journal entries
  -> publishes to notification-events
  -> notifications sends confirmation email/SMS
```

Why fully async: the tenant doesn't see autopay in real-time. Each step is independently retryable. If Stripe is slow or down, messages stay in Kafka until the circuit breaker closes. Why Celery Beat over cron: cron is stateless — if it fails mid-batch, you re-run everything (double charges) or manually figure out where it stopped. Celery Beat + idempotency keys = exactly-once semantics.

#### On-Demand Payment (Portal)
```
Tenant clicks Pay on portal.sfr3.com
  -> Payment API calls payment-providers (sync)
  -> payment-providers calls Stripe (sync)
  -> Stripe returns result (sync)
  -> Payment API saves payment record to DB (sync)
  -> returns response to tenant (sync)
  -> publishes payment.succeeded to payment-events (async)
  -> Kafka consumer creates journal entries (async)
  -> notifications sends confirmation (async)
```

Why sync for the user: when a tenant clicks "Pay", they need instant feedback. Making them wait for a Kafka round-trip means 5-30 seconds of uncertainty. Why async for journal entries: double-entry bookkeeping doesn't need to block the user response. If journal entry creation fails, the payment is still valid — the consumer retries from Kafka.

#### Webhook Processing
```
Stripe sends webhook
  -> payment-providers verifies signature
  -> publishes to provider-events Kafka topic
  -> returns 200 to Stripe immediately
  -> payments Kafka consumer picks up
  -> persists to provider_events table
  -> processes based on event type
  -> updates payment/charge/dispute status
  -> creates journal entries if financial impact
  -> publishes downstream events
```

Why return 200 immediately: Stripe has a 20-second timeout. Processing business logic inline (DB writes, journal entries, downstream events) risks timeout, causing Stripe to retry and send duplicates. By publishing to Kafka and returning 200, we decouple receipt from processing.

### 2.7 External Integrations

#### Stripe (Primary Payment Processor)
- **Payment Intents API**: Processing all payment types.
- **Customers API**: Each resident maps to a Stripe Customer.
- **Payment Methods API**: Tokenized storage of cards and bank accounts.
- **Disputes API**: Chargeback management and evidence submission.
- **Balance Transactions API**: Daily reconciliation.

Why Stripe: PCI compliance via tokenization (no raw card data touches our systems — SAQ-A instead of SAQ-D, saving $50-200K/year in audit costs). Built-in ACH via Stripe Financial Connections. Idempotency key support on all API calls — foundation for exactly-once payment processing. Comprehensive webhook system with retry (up to 3 days).

#### Plaid (Bank Account Verification)
- **Auth**: Instant bank verification for ACH (replaces 2-3 day micro-deposit verification).
- **Identity**: Verifies account holder matches the tenant, reducing unauthorized ACH returns.

### 2.8 Technology Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| API Framework | **FastAPI** (Python) | Async support, auto OpenAPI docs, Pydantic validation |
| Database | **PostgreSQL 16** (RDS Multi-AZ) | ACID transactions, JSONB for flexible metadata |
| Read Replica | **RDS PostgreSQL** | Reporting queries isolated from production writes |
| Cache/Locks/Broker | **Redis 7** (ElastiCache, Multi-AZ) | Idempotency keys, distributed locks, Celery broker |
| Event Bus | **Kafka** (MSK Provisioned, 3x kafka.t3.small) | Durable event backbone, replayable, partitioned |
| Task Scheduler | **Celery Beat + Workers** | Dynamic scheduling for charges, retries, reminders |
| Compute | **ECS Fargate** | Zero server management, auto-scaling, health checks |
| Load Balancer | **ALB** | SSL termination, routing, health checks |
| Monitoring | **New Relic Pro** | APM, logs, metrics, tracing, alerting |
| BI / Reporting | **Metabase** (self-hosted on ECS) | Finance team self-serve dashboards, connected to read replica |
| Email | **SendGrid** (Twilio) | Transactional email, templates, delivery tracking |
| SMS | **Twilio** | SMS notifications and alerts |
| Frontend | **React** (TypeScript) | Component ecosystem, Stripe Elements integration |
| CI/CD | **GitHub Actions** | Automated testing, linting, deployment pipelines |

#### Key Technology Decisions

**PostgreSQL over DynamoDB/MongoDB.** Double-entry bookkeeping requires ACID transactions — a payment that records as "succeeded" but has no journal entries means the ledger is wrong. Reconciliation requires JOINing payments against journal entries against Stripe transactions; doing this in DynamoDB means multiple queries + application-side joins. DynamoDB transactions have a 100-item limit. MongoDB has no ACID transactions across collections. PostgreSQL gives us ACID, JSONB for raw webhook payloads, advisory locks as Redis fallback, and database-level ENUM enforcement against invalid states.

**Kafka (MSK Provisioned) over SQS.** The critical differentiator is replay. During a Stripe outage (circuit breaker open), the consumer pauses and stops committing offsets. When Stripe recovers, all queued payments process from exactly where they stopped — automatically, in order. With SQS, messages go to a DLQ. Reprocessing 5,000 DLQ messages on the 1st of the month requires determining duplicates, respecting ordering, and separating outage failures from business failures. That's hours of manual work. Additionally, SQS has no native ordering (FIFO has a 3,000 msg/s limit), and fan-out requires SNS+SQS per consumer. Cost: $270/month — less than the engineering hours for one DLQ reprocessing incident.

**Celery Beat over Lambda/EventBridge.** Same Python codebase — charge generation, retry logic, and reconciliation share the same models, DB connections, and validation. With Lambda, we'd maintain a separate package with duplicated dependencies. No cold starts (Lambda adds 1-5s). Dynamic scheduling: when a new lease is activated, the consumer writes a schedule entry to the database. EventBridge would require an API call per lease. Risk: single-leader Celery Beat is a SPOF. Mitigation: ECS health checks, Redis heartbeat, P1 alert on restart loops. Even during downtime, charges are delayed, never lost — idempotency keys prevent duplicates on restart.

**ECS Fargate over EKS.** We have 8 containers. EKS control plane alone costs $73/month, plus RBAC, Helm, networking, and ingress complexity. Fargate: zero server management, per-second billing, auto-scaling, blue-green deployments. The containers are standard Docker images — portable to any platform if needed.

---

## 3. Data Model

### 3.1 Design Principles

- **Amounts as integers (cents)** — $1,500.00 = `150000`. Eliminates floating-point rounding. Native Stripe compatibility.
- **Append-only for financial data** — journal_entries and audit_log are never updated or deleted. Corrections use reversing entries.
- **Idempotency at every layer** — charges, payments, and provider events all have unique keys preventing duplicates.
- **UUIDs as primary keys** — generated by the application, not the database. Simplifies distributed systems.
- **ENUMs in the database** — status fields use PostgreSQL ENUMs. Application bugs can't write `"suceeded"` (typo).
- **Cross-service references by UUID, not FK** — payments references `lease_id` from leasing with no foreign key constraint across databases. Validated via API calls.

### 3.2 leasing Database

```
tenants
├── id (UUID, PK)
├── external_id (UNIQUE, from property management system)
├── first_name (VARCHAR)
├── last_name (VARCHAR)
├── email (VARCHAR)
├── phone (VARCHAR)
├── stripe_customer_id (VARCHAR)
├── status (ENUM: active, inactive, evicted)
├── created_at (TIMESTAMP)
├── updated_at (TIMESTAMP)

properties
├── id (UUID, PK)
├── address (VARCHAR)
├── city (VARCHAR)
├── state (VARCHAR)
├── zip (VARCHAR)
├── market (VARCHAR, e.g., "DFW", "ATL")
├── listed_rent (INTEGER, cents, current advertised/market rent)
├── status (ENUM: available, occupied, maintenance)
├── created_at (TIMESTAMP)
├── updated_at (TIMESTAMP)

leases
├── id (UUID, PK)
├── tenant_id (FK -> tenants)
├── property_id (FK -> properties)
├── monthly_rent (INTEGER, cents)
├── deposit_amount (INTEGER, cents)
├── lease_start (DATE)
├── lease_end (DATE)
├── rent_due_day (INTEGER, 1-28)
├── grace_period_days (INTEGER, default: 5)
├── late_fee_amount (INTEGER, cents)
├── autopay_enabled (BOOLEAN)
├── status (ENUM: pending, active, expired, terminated)
├── created_at (TIMESTAMP)
├── updated_at (TIMESTAMP)
```

**Key design choices:**
- `rent_due_day` capped at 1-28 to eliminate February edge cases (no 29th/30th/31st logic). Most rent is due on the 1st or 15th.
- `listed_rent` (property) differs from `monthly_rent` (lease) — a tenant paying $1,400 on last year's lease while market rent is $1,550. Used for BI revenue analysis.
- `autopay_enabled` is on the lease, not the tenant — a tenant could have sequential leases with different autopay settings, and autopay stops automatically when a lease terminates.

### 3.3 payments Database

```
charges
├── id (UUID, PK)
├── lease_id (UUID, references leasing lease)
├── type (ENUM: rent, deposit, late_fee, utility, pet_fee, parking, other)
├── description (VARCHAR)
├── amount (INTEGER, cents)
├── billing_period (VARCHAR, YYYY-MM)
├── due_date (DATE)
├── status (ENUM: pending, paid, partially_paid, overdue, waived)
├── idempotency_key (UNIQUE) -- composite: {lease_id}:{type}:{billing_period}
├── created_at (TIMESTAMP)
├── updated_at (TIMESTAMP)

payments
├── id (UUID, PK)
├── charge_id (FK -> charges)
├── tenant_id (UUID, references leasing tenant)
├── payment_method_id (FK -> payment_methods)
├── stripe_payment_intent_id (VARCHAR)
├── amount (INTEGER, cents)
├── status (ENUM: pending, processing, succeeded, failed, refunded, disputed, deferred)
├── failure_reason (VARCHAR)
├── failure_code (VARCHAR)
├── attempt_number (INTEGER)
├── is_fallback (BOOLEAN, was this a fallback charge)
├── idempotency_key (UNIQUE)
├── created_at (TIMESTAMP)
├── updated_at (TIMESTAMP)

payment_methods
├── id (UUID, PK)
├── tenant_id (UUID, references leasing tenant)
├── stripe_payment_method_id (VARCHAR)
├── type (ENUM: ach, card, digital_wallet)
├── last_four (VARCHAR)
├── bank_name (VARCHAR, nullable)
├── card_brand (VARCHAR, nullable)
├── is_default (BOOLEAN)
├── priority (INTEGER, for fallback ordering)
├── fallback_enabled (BOOLEAN, tenant consented to auto-fallback)
├── status (ENUM: active, expired, failed_verification)
├── created_at (TIMESTAMP)
├── updated_at (TIMESTAMP)

journal_entries
├── id (UUID, PK)
├── charge_id (FK -> charges, nullable)
├── payment_id (FK -> payments, nullable)
├── dispute_id (FK -> disputes, nullable)
├── reference_id (VARCHAR, groups debit+credit pair)
├── entry_type (ENUM: debit, credit)
├── account (ENUM: accounts_receivable, cash, revenue, fee_income, refund_expense, dispute_reserve)
├── amount (INTEGER, cents, always positive)
├── balance_after (INTEGER, cents, running balance for this account)
├── currency (VARCHAR(3), default: 'USD')
├── description (VARCHAR)
├── created_at (TIMESTAMP)
-- APPEND-ONLY: no updated_at, never update or delete

disputes
├── id (UUID, PK)
├── payment_id (FK -> payments)
├── stripe_dispute_id (VARCHAR)
├── amount (INTEGER, cents)
├── reason (ENUM: fraudulent, not_recognized, duplicate, product_not_received, general)
├── status (ENUM: needs_response, evidence_submitted, under_review, won, lost)
├── evidence_due_by (TIMESTAMP)
├── evidence_auto_submitted (BOOLEAN)
├── resolved_at (TIMESTAMP)
├── created_at (TIMESTAMP)
├── updated_at (TIMESTAMP)

provider_events
├── id (UUID, PK)
├── provider (ENUM: stripe, plaid)
├── source_type (ENUM: webhook, api_poll, sftp, manual)
├── event_id (UNIQUE) -- provider's unique event ID
├── event_type (VARCHAR)
├── payload (JSONB)
├── status (ENUM: received, processing, processed, failed)
├── attempts (INTEGER)
├── processed_at (TIMESTAMP)
├── created_at (TIMESTAMP)

reconciliation_reports
├── id (UUID, PK)
├── report_date (DATE)
├── status (ENUM: running, completed, failed)
├── total_transactions (INTEGER)
├── total_matched (INTEGER)
├── total_mismatched (INTEGER)
├── total_expected_amount (INTEGER, cents)
├── total_actual_amount (INTEGER, cents)
├── total_discrepancy_amount (INTEGER, cents)
├── started_at (TIMESTAMP)
├── completed_at (TIMESTAMP)
├── created_at (TIMESTAMP)

reconciliation_discrepancies
├── id (UUID, PK)
├── report_id (FK -> reconciliation_reports)
├── payment_id (FK -> payments, nullable)
├── stripe_transaction_id (VARCHAR)
├── discrepancy_type (ENUM: amount_mismatch, missing_internal, missing_stripe, status_mismatch, duplicate, timing)
├── expected_amount (INTEGER, cents)
├── actual_amount (INTEGER, cents)
├── difference (INTEGER, cents)
├── description (VARCHAR)
├── status (ENUM: flagged, auto_resolved, investigating, resolved, escalated, ignored)
├── follow_up_date (DATE, nullable)
├── follow_up_attempts (INTEGER, default: 0)
├── max_follow_ups (INTEGER, default: 3)
├── resolved_by (VARCHAR)
├── resolved_at (TIMESTAMP)
├── resolution_notes (TEXT)
├── created_at (TIMESTAMP)

audit_log
├── id (UUID, PK)
├── actor_type (ENUM: system, admin, tenant)
├── actor_id (VARCHAR)
├── action (VARCHAR, e.g., payment.created, refund.issued, dispute.submitted)
├── resource_type (VARCHAR)
├── resource_id (VARCHAR)
├── changes (JSONB) -- before/after snapshot
├── ip_address (VARCHAR)
├── created_at (TIMESTAMP)
-- APPEND-ONLY: no updated_at, never update or delete
```

**Key design choices:**
- `tenant_id` on payments is intentional denormalization. Kafka topics are partitioned by tenant_id — the consumer needs it without joining through charge → lease → tenant. Payment history queries filter by tenant_id directly.
- `is_fallback` on payments enables dispute prevention (if a tenant ever disputes a fallback charge, disable fallback permanently) and the 3-consecutive-failures check.
- `billing_period` is VARCHAR (YYYY-MM), not DATE, because it's used as a string key in the idempotency composite, not for date arithmetic.
- `balance_after` on journal_entries is a denormalized optimization. With millions of rows over 7 years, computing `SUM()` for every balance check is expensive. Updated in the same transaction that creates the entry, so always consistent.
- `event_type` on provider_events is VARCHAR, not ENUM, because Stripe adds new event types without our control. An ENUM would require a migration every time.
- `fallback_enabled` is per payment method, not per tenant — a tenant might trust ACH fallback but not want their credit card auto-charged (to avoid interest).

### 3.4 notifications Database

```
notifications
├── id (UUID, PK)
├── tenant_id (UUID)
├── type (ENUM: email, sms, in_app)
├── template (VARCHAR)
├── status (ENUM: pending, sent, delivered, failed, bounced)
├── sent_at (TIMESTAMP)
├── created_at (TIMESTAMP)
```

### 3.5 Amounts — Integer (Cents) Convention

All monetary amounts are stored as integers in cents. $1,500.00 = 150000.

- Database stores cents only.
- API responses include both: `"amount": 150000, "amount_display": "$1,500.00"`
- Eliminates floating-point rounding errors.
- Native compatibility with Stripe API (which uses cents).

---

## 4. Double-Entry Bookkeeping (Journal Entries)

### 4.1 Why Double-Entry

Single-entry bookkeeping (just recording payments) can't answer "how much do tenants owe us?" or "how much is held in dispute reserves?" Double-entry tracks money moving between accounts, so the balance of every account is always known and verifiable. Every financial event creates two entries that balance to zero — money moves between accounts, it never appears or disappears.

### 4.2 Accounts

| Account | What it represents |
|---------|-------------------|
| `accounts_receivable` | Money tenants owe us |
| `cash` | Money we've received |
| `revenue` | Earned income |
| `fee_income` | Convenience fees, late fees |
| `refund_expense` | Money returned to tenants |
| `dispute_reserve` | Money held during dispute |

### 4.3 Journal Entry Examples

**Rent charged ($1,500):**
| entry_type | account | amount |
|-----------|---------|--------|
| debit | accounts_receivable | 150000 |
| credit | revenue | 150000 |

**Payment received via ACH:**
| entry_type | account | amount |
|-----------|---------|--------|
| debit | cash | 150000 |
| credit | accounts_receivable | 150000 |

**Payment with convenience fee ($1,500 rent + $2.95 fee via card):**
| entry_type | account | amount |
|-----------|---------|--------|
| debit | cash | 150295 |
| credit | accounts_receivable | 150000 |
| credit | fee_income | 295 |

**Refund issued:**
| entry_type | account | amount |
|-----------|---------|--------|
| debit | refund_expense | 150000 |
| credit | cash | 150000 |

**Dispute opened:**
| entry_type | account | amount |
|-----------|---------|--------|
| debit | dispute_reserve | 150000 |
| credit | cash | 150000 |

**Dispute won (money returned):**
| entry_type | account | amount |
|-----------|---------|--------|
| debit | cash | 150000 |
| credit | dispute_reserve | 150000 |

**Dispute lost (tenant owes again):**
| entry_type | account | amount |
|-----------|---------|--------|
| debit | accounts_receivable | 150000 |
| credit | dispute_reserve | 150000 |

### 4.4 Append-Only and Corrections

Journal entries are never updated or deleted. This is enforced at the application level and can be enforced at the database level with a trigger. Why: if someone updates a journal entry, there's no record of what it used to say. Financial records must be immutable for audit compliance (IRS 7-year retention).

Corrections use reversing entries:
```
Original (wrong — charged $1,600 instead of $1,500):
  reference_id: ref_001
  debit  accounts_receivable  160000
  credit revenue              160000

Reversing entry (undo):
  reference_id: ref_002
  debit  revenue              160000
  credit accounts_receivable  160000

Correct entry:
  reference_id: ref_003
  debit  accounts_receivable  150000
  credit revenue              150000
```

After correction, the ledger shows the original, the reversal, and the correct entry. An auditor can see exactly what happened and when.

### 4.5 Validation

Each debit+credit pair shares a `reference_id`. Validation:
```sql
-- Every reference_id must balance to zero
SELECT reference_id
FROM journal_entries
GROUP BY reference_id
HAVING SUM(CASE WHEN entry_type = 'debit' THEN amount ELSE -amount END) != 0;
-- Must return zero rows
```

Global balance check:
```sql
SELECT
  SUM(CASE WHEN entry_type = 'debit' THEN amount ELSE 0 END) as total_debits,
  SUM(CASE WHEN entry_type = 'credit' THEN amount ELSE 0 END) as total_credits
FROM journal_entries;
-- These must be equal
```

---

## 5. Payment Processing Strategy

### 5.1 Payment Methods & Trade-offs

| Method | Cost | Settlement | Risk | Use Case |
|--------|------|-----------|------|----------|
| **ACH** | ~$0.50-1.00 flat | 3-5 business days | Returns (NSF, unauthorized) | **Default for rent** — lowest cost |
| **Credit Card** | ~2.5-3.0% + $0.30 | 2 business days | Chargebacks | One-time payments, deposits |
| **Debit Card** | ~1.0% + $0.25 | 2 business days | Lower chargeback risk | Good middle ground |
| **Digital Wallet** | Same as underlying card | Same as card | Same as card | Mobile convenience |

**Convenience fee**: Charged on card payments to encourage ACH adoption. Configurable per state/property (some states prohibit surcharges). Recorded as separate `fee_income` in journal entries — not mixed into revenue, giving finance clear visibility into actual rent collected vs. fees earned.

### 5.2 Payment Methods per Tenant

- Multiple payment methods supported, one marked as default.
- Each method has a `priority` field for fallback ordering — tenants control which backup is used first.
- Tenant must explicitly consent to auto-fallback (`fallback_enabled` per payment method).

### 5.3 Charge Types & Triggers

| Trigger | Type | Examples |
|---------|------|---------|
| **Scheduled** (Celery Beat, event-driven) | Recurring charges | Monthly rent, pet fees, parking |
| **Rule-based** (automatic) | System-generated | Late fees after grace period |
| **Manual** (admin API) | Ad-hoc | Utilities, one-time charges, adjustments |

All three produce the same `charge.created` Kafka event and flow through the same payment pipeline. A utility charge gets the same journal entries, notifications, and collection logic as rent — no separate code path to maintain.

### 5.4 Deposits

Deposits are a charge with `type=deposit`. Status flow: `held -> applied | refunded`. Goes through the same payment pipeline. Return deadlines vary by state (14 days in Arizona, 45 in Alabama) and are enforced per property jurisdiction.

### 5.5 Payment Lifecycle

```
CREATED -> PROCESSING -> SUCCEEDED -> SETTLED
               |               |
               |               +-> DISPUTED -> WON
               |                       |
               +-> FAILED              +-> LOST -> accounts_receivable reopened
                    |
                    +-> RETRY (fallback or scheduled)
                    |
                    +-> DEFERRED (circuit breaker open)
                    |
                    +-> ABANDONED (max retries exhausted)
```

### 5.6 On-Demand vs Scheduled Payments

| Type | Flow | User Experience |
|------|------|----------------|
| **On-demand** (portal) | Synchronous: API -> Stripe -> response to tenant. Async: journal entries, notifications via Kafka. | Instant feedback: succeeded or failed |
| **Scheduled** (autopay) | Async: Celery Beat -> Kafka -> payment-providers -> Stripe -> webhook -> Kafka -> update | Tenant receives notification after processing |

### 5.7 Retry Logic — Failure-Type-Dependent

Not all failures are the same. A stolen card will never work. An NSF might work on payday. An expired card needs tenant action. Retrying a stolen card wastes API calls and could look like fraud to Stripe.

| Failure Type | Stripe Error | Action |
|-------------|-------------|--------|
| **Insufficient funds** | `insufficient_funds` | Retry on next likely payday (1st or 15th) |
| **Card expired** | `expired_card` | Don't retry. Immediate fallback to next method. Notify tenant to update. |
| **Hard decline** | `stolen_card`, `lost_card` | Don't retry. Don't fallback. Flag for manual review. |
| **Network / temporary** | 5xx, timeout | Circuit breaker handles. Resume when Stripe recovers. |
| **Card declined** | `card_declined` | Immediate fallback to next method. |

Default retry schedule (for retryable failures):

| Attempt | Delay | Action |
|---------|-------|--------|
| 1 | Immediate | Process payment |
| 2 | +3 days | Retry, notify tenant |
| 3 | +5 days | Retry, escalate notification |
| 4 | +7 days | Final retry, notify property manager |
| After 4 | — | Mark as abandoned, manual intervention |

### 5.8 Autopay Fallback Strategy

When autopay payment fails on the default method, the system applies 5 safety checks before charging a backup method:

1. **Check if fallback is enabled** for this tenant (explicit consent required — without it, any fallback is legally questionable).
2. **Check if default has failed 3+ consecutive months** → if yes, disable auto-fallback, notify tenant to update. The default is effectively dead; continuing the fail→fallback cycle creates frustration.
3. **Check if tenant has ever disputed a fallback charge** → if yes, fallback is permanently disabled. One dispute signals the tenant doesn't want automatic fallback.
4. **Send 24-hour warning notification**: "Your ACH failed. Your backup Visa ending 4242 will be charged in 24 hours unless you take action." Why not immediate fallback: if ACH fails and we instantly charge the credit card, the tenant may dispute saying "I didn't authorize this." The 24h window gives them time to act and creates documentary evidence for dispute defense.
5. **After 24 hours, fallback task fires**:
   - Check if charge is already paid (tenant may have paid manually during the window) → skip.
   - Charge backup method.
   - Notify tenant of fallback charge.

Manual payments (portal): No auto-fallback. Show failure to tenant, let them choose another method.

### 5.9 Partial Payments

Some states legally require landlords to accept partial rent payments. The system supports this:

- A tenant pays $800 against a $1,500 charge. The payment is recorded normally. The charge status moves to `partially_paid`.
- Multiple `payments` records reference the same `charge_id`, each for a different amount.
- The remaining $700 balance is tracked as the difference between `charges.amount` and the sum of succeeded payments for that charge.
- Journal entries are created for each partial payment (debit cash, credit AR for the partial amount).

**Legal nuance:** In some jurisdictions, accepting partial payment waives the right to evict for that month. The system flags partial payments for property managers and the state compliance rules control whether partial payment acceptance is automatic or requires admin approval.

### 5.10 Circuit Breaker (Stripe API)

On peak days (1st/15th), ~10,000 payments fire. If Stripe goes down and we keep hammering it, we exhaust API rate limits and fill DLQs with thousands of messages to manually reprocess. The circuit breaker prevents this.

| State | Behavior |
|-------|----------|
| **Closed** (normal) | Call Stripe normally. Track error rate. |
| **Open** (Stripe down) | Stop calling Stripe. Kafka consumer pauses, stops committing offsets. |
| **Half-open** (testing) | Allow one test request. If succeeds → close. If fails → stay open. |

**Trigger**: Error rate > 10% in a 5-minute window. Why 10%: 1% is too sensitive (normal card declines could trigger it), 50% is too late (hundreds of failing requests already sent).

**4xx vs 5xx distinction**: A 4xx (card_declined, insufficient_funds) is a real business outcome — Stripe processed the request and rejected it. Offset is committed. A 5xx is an outage — outcome unknown, offset NOT committed. Without this distinction, 50 declined cards could falsely open the circuit breaker.

**Recovery**: 3 consecutive successes close the circuit (one success could be a fluke during a flapping outage). Consumer resumes from the first uncommitted offset. All queued payments process automatically. Idempotency keys prevent double charges.

**Why circuit breaker + pause over DLQ:**

| Approach | During outage | After recovery | Manual work |
|----------|--------------|----------------|-------------|
| **DLQ** | Failed messages go to separate queue | Someone writes a script to reprocess 5,000 messages, handling order and dedup | Hours to days |
| **Circuit breaker + pause** | Messages stay in Kafka at original offsets | Consumer resumes automatically, in order | Zero |

---

## 6. Chargeback & Dispute Management

### 6.1 Flow

1. Stripe webhook `charge.dispute.created` arrives via payment-providers.
2. payments Kafka consumer creates `disputes` record.
3. System auto-gathers evidence based on dispute reason — immediately, so it's ready when the finance team opens the notification. Tailored evidence per reason improves win rates.
4. P2 notification sent to finance team with pre-filled evidence.
5. Finance team reviews and submits via admin dashboard (Stripe Disputes API). Not fully automated because custom narratives improve win rates.
6. If deadline is 24 hours away with no review → auto-submit pre-filled evidence. Missing the deadline means automatic loss — the safety net ensures we never miss one.
7. Track resolution. Update journal entries: won → reverse dispute_reserve to cash; lost → dispute_reserve to accounts_receivable (tenant owes again, collection team can pursue).

### 6.2 Evidence Templates by Dispute Reason

| Reason | Auto-Gathered Evidence | Narrative Focus |
|--------|----------------------|-----------------|
| `fraudulent` | Signed lease, Plaid bank verification, previous payments from same method, tenant contact info | "Tenant verified identity, signed lease, has history of payments" |
| `not_recognized` | Billing descriptor, confirmation email sent, charge details with property address | "Charge clearly labeled, confirmation sent, matches lease terms" |
| `duplicate` | Full payment history showing single charge per period | "Only one charge exists for this billing period" |
| `product_not_received` | Lease agreement, move-in date, key handoff record, maintenance history | "Tenant occupied property, services provided per lease" |
| `general` | Full bundle — lease, payments, communications | Admin must add specific narrative |

### 6.3 Prevention

- Clear billing descriptors: `SFR3 RENT 123 MAIN ST` — tenant sees it on their statement and recognizes the charge.
- Payment confirmation emails with amount and property address.
- Plaid account verification reduces unauthorized ACH disputes.
- Explicit fallback consent + 24-hour fallback warning eliminates "I didn't authorize this" disputes on backup methods.
- Stripe penalizes merchants above 0.75% dispute rate. At 10,000 payments/month, that's 75 disputes maximum.

---

## 7. Reconciliation

### 7.1 Why Reconciliation Exists

Every other reliability mechanism can fail. Idempotency: Redis could be down. Circuit breaker: threshold could be misconfigured. Kafka offsets: consumer bug could commit prematurely. Reconciliation is the ultimate safety net — regardless of what went wrong during the day, it compares our ledger against Stripe's records and flags any discrepancy.

### 7.2 Daily Reconciliation (6 AM UTC)

Celery worker fetches Stripe balance transactions for the previous day and compares against internal journal entries (account = cash). Why daily: catches everything within 24h. Real-time reconciliation would flag every ACH transaction as "unmatched" until settlement (3-5 days). Why 6 AM UTC: after processing is complete, before the business day starts. UTC avoids timezone ambiguity across 20 states.

### 7.3 Discrepancy Types and Auto-Resolution

| Type | Cause | Auto-fixable? | Action |
|------|-------|---------------|--------|
| `timing` | ACH not yet settled | **Yes** | Schedule follow-up after settlement window. Auto-resolve if settled. Escalate after 3 follow-ups. |
| `missing_internal` | Missed webhook | **Yes** | Fetch from Stripe API, create missing payment + journal entries. Safe because Stripe is the source of truth for what they processed. |
| `status_mismatch` | Webhook processed but status not updated | **Yes** | Sync status from Stripe, create missing journal entries. |
| `amount_mismatch` | Different amounts | **Partial** | Auto-resolve if difference equals Stripe processing fee. Otherwise flag. |
| `missing_stripe` | Our DB has a record Stripe doesn't | **No** | Something is seriously wrong — possible double-creation bug, test data in production. Human investigation required. |
| `duplicate` | Payment recorded twice | **No** | Human review required. |

### 7.4 Discrepancy Status Flow

```
flagged
  +-> auto_resolved       (system fixed automatically)
  +-> investigating        (human picked up or auto-fix failed)
  |     +-> resolved       (human fixed)
  |     +-> escalated      (needs senior/finance)
  +-> escalated            (serious: ACH return, repeated failure)
  |     +-> resolved       (human fixed)
  +-> ignored              (not a real issue)
```

### 7.5 ACH Timing Follow-Up

ACH discrepancies get a `follow_up_date` set to 5 business days after initiation. Follow-up job checks daily:
- Stripe says settled → `auto_resolved`
- Stripe says failed/returned → `escalated` + reverse journal entries + reopen charge
- Still pending → increment `follow_up_attempts`. After 3 attempts → `investigating`

### 7.6 Safety Rails

- Auto-fixes run once per discrepancy (no infinite loops).
- All auto-fixes create audit_log entries and journal entries (ledger stays accurate).
- Daily summary of auto-fixes sent to finance team.
- If auto-fixes exceed 10 in one day → P2 alert. Something systemic is happening.

---

## 8. Reliability & Data Integrity

Each reliability mechanism catches failures the others miss:

```
Layer 1: Idempotency       → Prevents duplicates from retries
Layer 2: Distributed Locks → Prevents race conditions between concurrent processes
Layer 3: Atomic Transactions → Prevents partial state within a single database
Layer 4: Circuit Breaker   → Prevents cascading failures during external outages
Layer 5: Kafka Offsets     → Prevents message loss during consumer failures
Layer 6: Append-Only Records → Prevents data tampering and ensures audit trail
Layer 7: Reconciliation    → Catches everything else — the daily safety net
```

### 8.1 Idempotency

The system has 5 retry sources that can produce duplicates: Celery Beat (scheduler restart), Kafka consumers (crash before offset commit), Stripe webhooks (retries from slow response), tenant double-clicks, and network timeout retries. Without idempotency, each creates duplicate charges or payments. Double-charging 10,000 tenants on the 1st would be catastrophic.

| Layer | Mechanism | Key Format |
|-------|-----------|-----------|
| **API** | Redis cache (24h TTL) | Client-generated UUID |
| **Charges** | PostgreSQL UNIQUE constraint | `{lease_id}:{type}:{billing_period}` |
| **Payments** | PostgreSQL UNIQUE constraint | `{charge_id}:autopay:{attempt_number}` |
| **Stripe** | Stripe idempotency key header | Same as payment idempotency key |
| **Webhooks** | `provider_events.event_id` UNIQUE | Stripe's `evt_xxx` ID |
| **Journal entries** | UNIQUE constraint | `(payment_id, entry_type, account)` |

Why multiple layers: defense in depth. Redis catches API retries (fast, but Redis could be down). PostgreSQL UNIQUE catches application retries (reliable, but slower). Stripe idempotency catches Stripe-level retries. The probability of all layers failing simultaneously is effectively zero.

### 8.2 Distributed Locks

**The race condition:** A tenant with autopay clicks "Pay" manually at exactly the wrong moment. Both the API and Celery Beat read charge status as "pending", both call Stripe, tenant is charged twice.

Redis-based locks (`SET NX EX`) prevent this:

```python
lock_key = f"payment:{charge_id}"
acquired = redis.set(lock_key, request_id, nx=True, ex=30)
if not acquired:
    raise ConflictError("Payment already in progress for this charge")
```

**Why pessimistic locks over optimistic concurrency:** With optimistic concurrency, both processes call Stripe (the expensive operation) before detecting the conflict. With pessimistic locking, only one process calls Stripe — the second immediately gets "already in progress." In a payment system, "ask forgiveness" (optimistic) is worse than "ask permission" (pessimistic). We'd rather fail fast than succeed twice and clean up later.

**Why 30-second TTL:** Long enough for a normal round-trip (2-5 seconds) with generous margin. If the holder crashes, the lock expires and the next attempt proceeds. Too short (5s) risks expiring mid-processing. Too long (5min) blocks payment for 5 minutes after a crash.

**If Redis is down:** Fallback to PostgreSQL advisory locks (`pg_try_advisory_lock`). Released automatically if the connection drops.

### 8.3 Atomic Transactions

All financial state changes are wrapped in a single PostgreSQL transaction:

```sql
BEGIN;
  UPDATE charges SET status = 'paid' WHERE id = :charge_id;
  UPDATE payments SET status = 'succeeded' WHERE id = :payment_id;
  INSERT INTO journal_entries (debit, cash, 150000);
  INSERT INTO journal_entries (credit, accounts_receivable, 150000);
  INSERT INTO audit_log (...);
COMMIT;
```

If any statement fails, the entire transaction rolls back. The database is never in an inconsistent state.

**Why not the saga pattern:** All financial data lives in the same PostgreSQL database. Sagas are for distributed transactions across multiple databases. Double-entry bookkeeping requires atomicity — if we debit cash but the credit to AR fails, the ledger is out of balance. With a saga, we'd need compensating entries for the debit, which adds complexity without benefit. This is exactly why we kept journal entries in the payments database: to avoid distributed transactions.

**Kafka publishing happens after the transaction commits.** If Kafka is slow, we don't hold the DB transaction open. If Kafka publishing fails, the DB state is correct and reconciliation catches the inconsistency.

**The Stripe edge case:** What if Stripe succeeds but our DB write fails? Stripe has charged the tenant, but our database says the payment is still "processing." How we handle it: the idempotency key is already set in Stripe, so retries return the same result. Daily reconciliation detects `missing_internal` — Stripe has a transaction we don't — and auto-creates the missing records. This edge case is rare and fully recoverable without manual intervention.

### 8.4 Kafka Offset Management

Manual offset commits only. Never auto-commit.

| Scenario | Commit? | Why |
|----------|---------|-----|
| Processing succeeded | Yes | Normal flow |
| Stripe 4xx (card_declined) | Yes | Real business failure, not an outage |
| Stripe 5xx (server error) | No | Stripe couldn't process. Retry when recovered. |
| Network timeout | No | Unknown outcome. Retry with idempotency key. |
| Database error | No | Processing incomplete. Must retry. |
| Application bug | No | Stays in Kafka for reprocessing after fix. |

With auto-commit, Kafka marks messages as consumed on a timer. If the consumer crashes between auto-commit and processing, messages are lost. For financial operations, "at least once" delivery (manual commit) + idempotency = "exactly once" guarantee.

### 8.5 Event Durability

- Kafka messages replicated across 3 brokers (`replication.factor = 3`). `min.insync.replicas = 2`. Can lose 1 broker without data loss or downtime.
- 7-day retention. Enough to discover bugs, fix them, and replay. Most issues are caught within 24h by reconciliation.

### 8.6 Database Reliability & Disaster Recovery

- **RDS Multi-AZ**: Automatic failover to standby. ~30-60 second downtime on primary failure.
- **RPO** (Recovery Point Objective): < 1 minute. Continuous WAL archiving to S3.
- **RTO** (Recovery Time Objective): < 15 minutes. RDS failover (60s) + ECS auto-restart (30s) + Kafka consumer reconnect (10s).
- **Read replica**: Reporting queries isolated from production. ~1-2s lag, acceptable for dashboards.
- **Multi-AZ for all components**: RDS, ElastiCache Redis, MSK (3 brokers across 3 AZs), ECS tasks distributed.
- **Multi-region**: Not addressed in MVP. Adds significant complexity. At this scale, full AWS region failure is extremely rare.

---

## 9. Security & Compliance

### 9.1 PCI DSS Strategy

No raw card numbers, CVVs, or bank account numbers ever touch our systems. Stripe Elements (iframe) tokenizes card input client-side. We store only `stripe_payment_method_id`.

| Approach | PCI Level | Annual Audit Cost | Engineering Effort |
|----------|-----------|------------------|-------------------|
| Stripe tokenization (ours) | SAQ-A (simplest) | ~$0 (self-assessment) | ~2 hours/year |
| Self-hosted card vault | SAQ-D (most complex) | $50,000-200,000/year | 3-6 months + ongoing |

SAQ-D requires network segmentation, intrusion detection, quarterly vulnerability scans, penetration testing, and a 300+ control questionnaire. Disproportionate for a rent collection system.

### 9.2 Data Encryption

- **At rest**: RDS encryption (AES-256) with AWS-managed KMS keys.
- **In transit**: TLS 1.3 everywhere — ALB, internal service-to-service, database, Kafka, Redis. No exceptions.

### 9.3 Access Control

Role-based access control (RBAC) with three roles. SFR3 owns all properties (no multi-tenant hierarchy), so RBAC maps directly.

| Action | Tenant | Admin | System |
|--------|--------|-------|--------|
| Make a payment | Yes | — | Yes (autopay) |
| View own payment history | Yes | — | — |
| View any tenant's payments | — | Yes | Yes |
| Create a charge | — | Yes | Yes (scheduled) |
| Waive a charge / Issue refund | — | Yes | — |
| Submit dispute evidence | — | Yes | Yes (auto-submit) |
| Manage payment methods | Yes (own) | — | — |

Admin login requires MFA. Tenant login does not — adding MFA friction to 10,000+ tenants paying rent would reduce payment completion rates.

Authentication via external provider (Auth0/Cognito). JWT with 15-minute access tokens + 7-day refresh tokens. Stateless — any API instance can validate.

### 9.4 Secrets Management

All secrets in AWS Secrets Manager. Never in code, environment variables, or config files. ECS task definitions reference Secrets Manager ARNs — secrets injected at startup, never stored in task definitions. Database credentials rotate automatically every 30 days.

### 9.5 State-Specific Compliance

SFR3 operates across 20 states with varying laws:

| Compliance Area | Variation |
|-----------------|-----------|
| **Grace period** | Texas: 1 day. California: 3 days. Many states: 5 days. |
| **Late fee caps** | Some cap at 5% of rent, some flat $50, some no cap |
| **Convenience fee** | Prohibited in CO, CT, MA. Allowed with disclosure elsewhere. |
| **Partial payments** | Some states require acceptance. Accepting may waive eviction rights. |
| **Security deposit return** | 14 days (AZ) to 45 days (AL). Some states require interest. |

Implemented as a configuration map in code (not DB), versioned in git, reviewed in PRs. Laws change slowly (annually at most). Validation at the API layer: grace period >= state minimum, late fee <= state cap, convenience fee only if allowed.

### 9.6 Audit Trail

Every mutation logged to append-only `audit_log` table. Actor (system/admin/tenant), action, resource, before/after snapshot (JSONB), IP address. 7-year retention (IRS, SOX). Immutability enforced at application level and optionally via database trigger.

### 9.7 Webhook Security

- Stripe signature verification on every webhook (`stripe.webhooks.construct_event`). Without it, anyone discovering the endpoint could forge `payment_intent.succeeded` events.
- Replay protection: Stripe SDK rejects events older than 5 minutes. `provider_events.event_id` UNIQUE constraint catches anything that passes signature verification.
- payment-providers endpoint is not behind the ALB — direct HTTPS endpoint, only accepts valid Stripe signatures. Minimal public attack surface.

### 9.8 Rate Limiting

Application-level rate limiting (Redis-based). At ~100 requests/second peak, an API gateway is unnecessary overhead.

| Endpoint | Limit | Purpose |
|----------|-------|---------|
| `POST /payments` | 5/min per tenant | Prevents card testing |
| `POST /payment-methods` | 3/hour per tenant | Limits payment method enumeration |
| `POST /charges` (admin) | 50/min per admin | Prevents accidental bulk creation |
| `POST /refunds` (admin) | 10/min per admin | Slows potential abuse |
| General API | 100/min per IP | DDoS baseline |

---

## 10. Operational Considerations

### 10.1 Monitoring & Alerting

New Relic Pro for APM, logs, metrics, tracing. Alerts via PagerDuty/Slack.

**Payment Alerts:**

| Alert | Severity | Condition |
|-------|----------|-----------|
| Payment success rate drop | P1 | < 95% over 15 min |
| Circuit breaker opened | P1 | Stripe outage detected |
| Circuit breaker open > 15 min | P1 | Prolonged outage |
| No payments processed on due date | P1 | 2 hours past scheduler run |
| Daily collection below expected | P1 | < 70% by end of due date |
| Dispute evidence deadline in 24h | P1 | Auto-submit if no review |
| ACH return rate spike | P1 | > 3% return rate in a day |

**Infrastructure Alerts:**

| Alert | Severity | Condition |
|-------|----------|-----------|
| Kafka consumer lag | P1 | > 5 min behind |
| Celery Beat heartbeat stale | P1 | No heartbeat > 2 min |
| ECS task restart loop | P1 | Container crashing repeatedly |
| Kafka partition offline | P1 | Events not flowing |
| Reconciliation job failed | P1 | No visibility into yesterday |
| DB replication lag | P2 | Replica > 30s behind |
| Redis memory > 80% | P2 | Locks and idempotency at risk |
| PostgreSQL connection pool > 80% | P2 | API may reject requests |
| PostgreSQL storage > 80% | P2 | Plan capacity expansion |

**Business Alerts:**

| Alert | Severity | Condition |
|-------|----------|-----------|
| Reconciliation mismatch > $100 | P2 | Daily reconciliation |
| Dispute rate > 0.5% | P2 | Approaching Stripe 0.75% threshold |
| Fallback pattern detected | P2 | Tenant default failed 3+ months |
| Auto-fixes > 10 in one day | P2 | Systemic issue |
| Stripe API latency > 5s | P2 | Payments will feel slow |

**Security Alerts:**

| Alert | Severity | Condition |
|-------|----------|-----------|
| Multiple failed payments from same tenant | P2 | > 5 in 1 hour (card testing) |
| Unusual payment amount | P2 | > 3x lease monthly rent |
| Payment method added from new IP | P3 | Possible account takeover |
| Admin bulk action | P2 | > 10 waives/refunds in one session |
| Convenience fee in restricted state | P2 | Compliance violation |

### 10.2 Celery Beat Health

ECS Fargate health checks monitor Celery Beat. Redis heartbeat every minute, alert if stale > 2 minutes. If container fails → ECS kills and restarts automatically. P1 alert for restart loops.

Even if Beat is down for 10 minutes, nothing is lost. On restart, the scheduler reads from the DB, catches up on what's due, and idempotency keys prevent duplicate charges.

### 10.3 Financial Reporting

Metabase (self-hosted on ECS) connected to PostgreSQL read replica. Finance team self-serves.

| Frequency | Report |
|-----------|--------|
| Daily | Reconciliation report, cash position, collection summary |
| Monthly | Collection rate by property/market, aging report (0-30, 31-60, 61-90, 90+), payment method breakdown, delinquency report, dispute summary |
| Annual | Full audit trail export for tax compliance |

### 10.4 Success Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Payment success rate (first attempt) | > 97% | Succeeded / total attempts |
| Overall collection rate | > 99% | Collected / billed (monthly) |
| ACH adoption rate | > 80% | ACH / total payments |
| API response time (on-demand) | < 3s | New Relic APM |
| Scheduled payment processing | < 15 min full batch | New Relic + Celery metrics |
| Webhook processing latency | < 30s | provider_events timestamps |
| Dispute rate | < 0.5% | Disputes / total payments |
| Dispute win rate | > 70% | Won / total disputes |
| Reconciliation accuracy | 100% | Zero unresolved at month-end |
| System uptime | 99.95% | New Relic |
| Fallback success rate | > 80% | Fallback succeeded / attempted |
| Auto-resolved discrepancies | > 60% | Auto_resolved / total |

---

## 11. Data Retention

| Data | Retention | Rationale |
|------|-----------|-----------|
| Payments & journal entries | 7 years | IRS requirements for financial records |
| Audit logs | 7 years | Compliance and legal |
| Provider events (raw payload) | 90 days active, then archive | Debug/reconciliation needs |
| PII (tenant data) | Duration of tenancy + 3 years | State landlord-tenant law compliance |
| Notifications | 1 year | Operational data for dispute evidence |

All data stays in PostgreSQL. At our volume (~20-40 GB after 7 years), no archival pipeline needed. Revisit at 100GB.

**PII anonymization:** When retention expires, PII is redacted (`first_name = "REDACTED"`, `email = "redacted@example.com"`). Financial records are kept with anonymized references — balancing privacy with financial compliance.

---

## 12. Infrastructure & Cost

| Component | Service | Monthly Cost |
|-----------|---------|-------------|
| Compute (8 containers) | ECS Fargate | ~$160 |
| Primary Database | RDS PostgreSQL Multi-AZ | ~$70-150 |
| Read Replica | RDS PostgreSQL | ~$35-75 |
| Cache/Locks/Broker | ElastiCache Redis (Multi-AZ) | ~$25-50 |
| Event Bus | MSK Provisioned (3x kafka.t3.small) | ~$270 |
| Load Balancer | ALB | ~$25 |
| Monitoring | New Relic Pro (3 users) | ~$198 |
| BI | Metabase (ECS container) | ~$18 |
| Email | SendGrid | ~$20 |
| SMS | Twilio | ~$20 |
| **Total** | | **~$841-986/mo** |

### 12.1 Scaling

- **Payment API**: Horizontally scaled behind ALB. Stateless.
- **Kafka consumers**: Scale by adding instances (up to partition count).
- **Celery Beat**: Single instance (leader pattern). ECS health checks ensure uptime.
- **Celery workers**: Scale horizontally for reconciliation.
- **Peak load**: 1st and 15th see 5-10x traffic. ECS auto-scaling on CPU. Scheduled scaling can pre-warm containers.

### 12.2 Deployment

- Containerized via Docker, orchestrated with ECS Fargate.
- Blue-green deployments for zero-downtime releases.
- Database migrations via Alembic as pre-deploy jobs. Backward-compatible changes only — old and new code run simultaneously during blue-green.
- Separate repos per service, independent deploy pipelines via GitHub Actions.

---

## 13. Repositories

| Repo | Language | Type |
|------|----------|------|
| `leasing` | Python (FastAPI) | Backend service |
| `payments` | Python (FastAPI + Celery) | Backend service |
| `payment-providers` | Python (FastAPI) | Backend service |
| `notifications` | Python | Backend service |
| `portal` | TypeScript (React) | Frontend app — portal.sfr3.com |
| `admin-dashboard` | TypeScript (React) | Frontend app — admin.sfr3.com |
