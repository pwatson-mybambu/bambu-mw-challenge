# Migration Plan

## Scope & Goals
Migrate notification functionality from the monolith to the **Notification Service** with **zero downtime**, preserved data integrity, and controlled risk. Reads and writes move gradually; events flow via RabbitMQ; external adapters remain simulated.

## Target Data Model (Delta from Monolith)
- Tables: `notification_templates`, `notification_logs`, `user_preferences` (clean names).
- ENUMs (PostgreSQL): `notification_type = {email,sms,push}`, `notification_status = {pending,sent,failed,bounced}` (**lowercase** values).
- Additions: `notification_logs.content`, `notification_logs.created_at`.
- Indexing: composite `(user_id, created_at)`; optional filters on `status`.
- Managed via **Alembic** migrations.

## Phases

### Phase 1 — Setup & Prep
- Deploy service, configure DB & RabbitMQ, enable app logs/health.
- Apply DB schema & ENUM migrations (Alembic).
- Prepare data sync path (CDC or Outbox) from monolith to service DB.

### Phase 2 — Data Migration
- **Bulk load** templates, preferences, and historical logs.
- Start **continuous sync** (CDC/Outbox) to apply changes incrementally.
- Validate sample rows & counts; set up automated drift checks.

### Phase 3 — Dual-Write
- Update monolith to **write** to both DBs (or emit outbox events consumed by the service).
- Add circuit breaker + metrics around dual-writes.
- Monitor error rate, lag, and write latency.

### Phase 4 — Traffic Shift (Reads)
- Route a small % of **reads** to the service (via gateway/feature flag).
- Ramp 10% → 25% → 50% → 100% with SLO/error/latency guards.
- Keep monolith read path as fallback during ramp.

### Phase 5 — Cutover & Cleanup
- Route **100%** of reads/writes to the service.
- Remove dual-write in monolith; keep sync temporarily for safety.
- Decommission monolith notification code after stable period; archive data snapshots.

## Zero-Downtime Tactics
- Dual-write (or Outbox + consumer) during migration.
- Gradual traffic shifting with feature flags.
- Circuit breakers and fallbacks to monolith path.
- Health/readiness checks; error budgets gating each ramp step.

## Data Consistency
- Initial **bulk copy** then **CDC/Outbox** for changes.
- Idempotent consumers; deterministic keys.
- Automated **consistency checks** (row counts, hashes) and alerting.
- On drift: reconcile via replays or targeted fixes.

## Rollback
- Flip feature flag to route traffic back to monolith.
- Disable dual-write only after parity is restored.
- Reconcile data (replay outbox / rerun sync), investigate RCA, retry rollout.

## Monitoring & SLOs
- API latency/error rate, DB replication lag, CDC queue depth, event publish/consume rates.
- Business KPIs: send success %, failure %, end-to-end time-to-send.

## Timeline
- **Week 1**: Setup & Prep
- **Week 2**: Bulk + Continuous Sync
- **Week 3**: Dual-Write
- **Week 4**: Traffic Shift (Reads → 100%)
- **Week 5**: Cutover & Cleanup
