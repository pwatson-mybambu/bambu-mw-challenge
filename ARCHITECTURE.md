# Architecture Documentation

---

## Overview
The Notification Service is a containerized FastAPI microservice built with **clean architecture**. It delivers notifications across **Email**, **SMS**, and **Push** via **simulated adapters**. It persists **templates**, **logs**, and **user preferences** in PostgreSQL and emits **domain events** to RabbitMQ.

The app is **stateless**, exposes **health/metrics**, supports **graceful shutdown**, and uses **OpenTelemetry** initialization for tracing.

---

## Architecture Layers & Key Modules

### API Layer (`api/v1/`)
- `routes.py` — REST endpoints for notifications, templates, user preferences, and a **dev** endpoint (`/dev/simulate-flow`).
- `schemas.py` — Pydantic models & enums for request/response.
- `middleware.py` —
  - `AuthMiddleware` (placeholder): extracts a Bearer token (if present) and stores `request.state.user_id` (no JWT validation).
  - `RateLimitMiddleware` (placeholder): adds static rate‑limit headers.
  - `LoggingMiddleware`: request/response logs with `X-Request-ID` header.
- Health endpoints are wired in `main.py` (not in `api/v1`).

### Core Layer (`core/`)
- `models.py` — SQLAlchemy models & Postgres ENUMs:
  - `NotificationTemplate`, `NotificationLog`, `UserPreference`
  - ENUMs: `notification_type (email|sms|push)`, `notification_status (pending|sent|failed|bounced)`
- `repositories.py` — repositories per aggregate (`BaseRepository`, + specific repos).
- `services.py` — business logic:
  - `NotificationService` (send, CRUD, preference checks, events, circuit breaker, retry)
  - `UserPreferenceService` (get/update preferences, emits `preference.updated`)

### Infrastructure (`infra/`)
- `database/connection.py` — async SQLAlchemy engine/session provider.
- `database/migrations/` — Alembic migrations.
- `telemetry.py` — Prometheus metrics helpers and OpenTelemetry setup used by `main.py` and routes (e.g., `track_send`, `record_send_result`).

### Adapters (`adapters/`)
- `email.py`, `sms.py`, `push.py` — provider mocks (no external network calls).

### Events (`events/`)
- `publisher.py` — `EventPublisher` (RabbitMQ via `pika`), JSON envelope, basic retries.
- `consumer.py` — `EventConsumer` (RabbitMQ via `pika`), handler registry, **DLQ**, **idempotency** using a `processed_events` store (SQLite by default via SQLAlchemy) plus in‑memory cache.

### Application Entry (`main.py`)
- FastAPI factory with **lifespan**: startup/readiness gates, **graceful shutdown**, **metrics** mount, **tracing** setup, and **in‑flight** protection.

---

## HTTP API

Base URL: `http://localhost:8000`

### System
- `GET /` — service welcome & doc links
- `GET /health/live` — liveness (no dependencies)
- `GET /health/startup` — startup complete gate
- `GET /health/ready` — readiness (DB & RabbitMQ probed; fails while draining)
- `GET /metrics` — Prometheus exposition
- **Docs**: `GET /api/v1/docs` (Swagger UI), `GET /api/v1/redoc`, `GET /api/v1/openapi.json`

### Notifications (`/api/v1/notifications`)
- `POST /send` → **202 Accepted**
  - Validates `user_id`, `template_id` as integers and `type` as enum.
  - Preference gates (disabled channel → **400**).
  - Error mapping:
    - `ProviderTimeoutError` → **503**
    - `AdapterError` (email/sms/push) → **502**
    - `InvalidTemplateError` → **400**
    - Unexpected → **500**
  - Emits `notification.created` (always), then `notification.sent` or `notification.failed`.
- `GET /{id}` → **200** / **404**
- `GET /user/{user_id}?skip&limit` → **200** (paginated list)
- `PUT /{id}/status` → **200** / **404**

### Templates (`/api/v1/templates`)
- `GET /` (paginated)
- `POST /` → **201** (duplicate name currently returns **500** via `IntegrityError` path)
- `GET /{id}` → **200** / **404**
- `PUT /{id}` → **200** / **404**
- `DELETE /{id}` → **204** / **404**

### User Preferences (`/api/v1/preferences`)
- `GET /user/{user_id}` → **200** / **404**
- `PUT /user/{user_id}` → **200** (parses `quiet_hours_*` `"HH:MM:SS"` strings to `time`)

### Dev Utility (`/api/v1/dev`)
- `POST /simulate-flow?channel={email|sms|push}&mode={success|random_failure|timeout}&user_id=`
  - Auto‑creates a demo template if missing and ensures prefs.
  - Sends via adapter mocks; persists `NotificationLog`.
  - Publishes events; increments metrics via `infra.telemetry` helpers.
  - Returns JSON with `log_id` and `event_id`.

---

## Domain & Persistence

### Models (selected fields)
- **NotificationTemplate**
  - `id`, `name (unique)`, `subject`, `body`, `type (ENUM)`, `variables (JSON)`
  - `created_at`, `updated_at`
- **NotificationLog**
  - `id`, `user_id`, `template_id (FK, SET NULL)`, `type (ENUM)`, `status (ENUM)`
  - `content`, `sent_at`, `error_message`, `meta_data (JSON)`
  - `created_at`
  - Index: `("user_id", "created_at")` (desc by query order)
- **UserPreference**
  - `id`, `user_id (unique)`
  - `email_enabled`, `sms_enabled`, `push_enabled`
  - `quiet_hours_start`, `quiet_hours_end`
  - `updated_at`
  - Check constraint: `(quiet_hours_start IS NULL) = (quiet_hours_end IS NULL)`

### Repositories
- Generic CRUD via `BaseRepository`.
- Specific queries:
  - `NotificationTemplateRepository.get_by_name(name)`
  - `NotificationLogRepository.get_by_user_id(user_id, skip, limit)`
  - `UserPreferenceRepository.get_by_user_id(user_id)` / `create_or_update(user_id, data)`

---

## Resilience (Extension 2)

### Health Probes
- **Liveness**: returns static `{"status":"alive"}`.
- **Startup**: true after app initialization completes.
- **Readiness**:
  - Blocks while **draining** or not accepting traffic.
  - Probes Postgres and RabbitMQ via TCP connect (host/port extracted from env).

### Graceful Shutdown
- On `SIGTERM`: sets **draining**, stops being ready; an **in‑flight** counter waits (bounded) for requests to finish; then closes resources.

### Circuit Breaker
- States: `closed` ↔ `open` ↔ `half-open` (limited probes).
- Parameters: `failure_threshold`, `timeout`, `half_open_attempts`.
- Applied to adapter dispatch (`NotificationService._send_notification_via_adapter`).

### Retries
- `@retry(max_attempts=3, backoff_factor=1, max_delay=30)` around `send_notification`.
- Best‑effort DB `session.rollback()` between attempts (if present).
- 4xx `HTTPException` are **not retried**.

### Metrics & Logging
- Prometheus metrics via `infra.telemetry`:
  - send counters, duration histogram, queue size gauge, error counters (as defined in code).
  - In routes, `track_send(channel)` context and `record_send_result(channel, status)` are used.
- Structured logs (stdout). `LoggingMiddleware` adds `X-Request-ID` per request.

### Tracing
- `infra.telemetry.setup_tracing(app)` is called at startup (OTel initialization).

---

## Event Streaming (Extension 3)

### Publisher (`events/publisher.py`)
- RabbitMQ **topic** exchange (durable), default name: `notifications`.
- JSON **envelope** published with fields:
  - `event_id`, `event_type`, `aggregate_id` (defaults to `user:{user_id}`), `user_id`,
  - `correlation_id`, `causation_id`, `payload`, `metadata`, `timestamp`, `version`.
- Basic retries with exponential backoff and reconnect.

**Routing keys used by the service**
- `notification.created`
- `notification.sent`
- `notification.failed`
- `preference.updated`

### Consumer (`events/consumer.py`)
- Declares queue (default `notifications`), binds keys (default `#`), sets **prefetch**.
- **DLQ** enabled by default (`{queue}.dlq`) via dead‑letter arguments.
- **Idempotency**: stores processed `event_id` in memory and optionally a DB table `processed_events` (SQLAlchemy). Replays are skipped.
- Handler registry supports sync/async handlers.

> Delivery semantics: **at‑least‑once** with **idempotent** consumers; no transactional outbox/CDC in the producer.

---

## Security
- **Auth**: placeholder only (no JWT validation, no API key). `request.state.user_id` is set to the Bearer token string or `"anonymous"`.
- **CORS**: `allow_origins=["*"]` (development‑friendly).

---

## Scalability
- Async FastAPI + async SQLAlchemy.
- Stateless pods (horizontal scale).
- Connection pooling tuned in `infra/database/connection.py` (see code).
- Broker absorbs bursts; consumer prefetch controls back‑pressure.

---

## Operations

- **Docs**: `/api/v1/docs`, `/api/v1/redoc`, `/api/v1/openapi.json`
- **Health**: `/health/live`, `/health/startup`, `/health/ready`
- **Metrics**: `/metrics`
- **Shutdown**: container sends SIGTERM → service drains → exits cleanly

Log correlation:
- Middleware adds `X-Request-ID` and logs request/response with timing.

---

## Future Options (not implemented)
- Transactional **Outbox** & **CDC** for publish guarantees.
- Kafka as an alternative broker.
- Real providers (SES/Twilio/FCM) behind adapter interfaces.
- Redis‑backed rate limiting and request quotas.
- Rich tracing spans per operation (beyond initialization).

