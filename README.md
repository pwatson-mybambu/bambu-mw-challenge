# Notification Service

A production‑minded microservice for managing notifications, templates, and user preferences — with **resilience 
(health, graceful shutdown, metrics, tracing)** and **advanced event streaming (RabbitMQ)**.

---

## ⚡ TL;DR — One‑Minute Smoke Test

```bash
# 1) Bring everything up
docker compose up --build -d

# 1.5) Ensure the DB exists (ignore "already exists" error)
docker compose exec -T postgres psql -U postgres -c "CREATE DATABASE notification_service;"

# 2) Update the database
docker compose run --rm notification-service alembic upgrade head

# 3) Check health
curl -s localhost:8000/health/live
curl -s localhost:8000/health/ready

# 4) Generate traffic end‑to‑end (creates a template, sends a notification,
#    publishes an event, the consumer processes it, metrics increment)
curl -s -X POST "http://localhost:8000/api/v1/dev/simulate-flow?channel=email&mode=success"

# 5) Verify metrics (look for notification_* counters/histograms)
curl -s localhost:8000/metrics/ | grep notification_ | sort

# 6) Open API docs
#    Swagger UI: http://localhost:8000/api/v1/docs
#    ReDoc:      http://localhost:8000/api/v1/redoc
```

> Logs will show the **provider mocks** sending, the **consumer** handling events, and **graceful shutdown** when stopping the container.

---

## ✨ What’s Included

- **REST API** for notifications, templates, and user preferences
- **Resilience**: `/health/{live,ready,startup}`, graceful shutdown, retries, circuit breaker
- **Observability**: Prometheus metrics at `/metrics`, structured logs (JSON), OpenTelemetry tracing
- **Event Streaming**: RabbitMQ producer + consumer, DLQ, idempotency keys, ordering per aggregate
- **Dev Utilities**: `/api/v1/dev/simulate-flow` to demo E2E in seconds
- **Docs**: OpenAPI/Swagger + examples

> External providers (SMTP/SMS/Push) are **simulated**; no real network calls are made.

---

## 🧱 Architecture (Clean Layers)

```
notification-service/
├── api/
│   └── v1/
│       ├── routes.py          # REST endpoints
│       ├── schemas.py         # Pydantic I/O
│       └── middleware.py      # auth, logging, rate-limit hooks (simple)
├── core/
│   ├── models.py              # SQLAlchemy models
│   ├── services.py            # business logic (send, template render, prefs)
│   └── repositories.py        # data access (templates, logs, prefs)
├── adapters/
│   ├── email.py               # SMTP mock adapter
│   ├── sms.py                 # Twilio mock adapter
│   └── push.py                # Firebase mock adapter
├── events/
│   ├── publisher.py           # RabbitMQ publisher
│   └── consumer.py            # RabbitMQ consumer (worker)
├── infra/
│   ├── database.py            # engine/session factory
│   ├── migrations/            # Alembic
│   └── telemetry.py           # metrics/tracing setup
├── tests/                     # unit + integration
├── Dockerfile
├── docker-compose.yml
└── README.md                  # (this file)
├── .coveragerc                # Coverage rules (omit tests, alembic, etc.)
├── .dockerignore              # Trim build context (venv, __pycache__, .env, etc.)
├── .gitignore                 # Standard Python/IDE stuff + .env
├── .env.example               # Canonical env vars; users copy to .env
├── alembic.ini                # Alembic config pointing to infra/migrations
├── logging.conf               # Python logging config; uvicorn/app JSON format
├── pytest.ini                 # pytest defaults (asyncio mode, testpaths, addopts)
├── requirements.txt           # Pinned deps for Docker build
```

Key design points:
- **API → Service → Repository** (dependency-inverted)
- Providers behind **adapters** (easily swappable/mocked)
- **Event-driven** integration for decoupled side effects
- **Metrics + tracing** around every critical hop

---

## 🔧 Prerequisites

- Docker & Docker Compose
- Python 3.11 (only if running locally without Docker)
- `curl` for quick tests

---

## ⚙️ Environment

Copy `.env.example` to `.env`:

> Service names `postgres` and `rabbitmq` match `docker-compose.yml`. Email/SMS/Push adapters are **mocked** but read these envs for realism.

---

## ▶️ Run

```bash
docker compose up --build
# or detached
docker compose up --build -d
```

Graceful stop:
```bash
docker compose down
# or simulate SIGTERM-only
docker stop notification-service
```

---

## 🧪 “Simulate Flow” (Dev Endpoint)

```
POST /api/v1/dev/simulate-flow
Query:
  channel=email|sms|push         # default: email
  mode=success|random_failure|timeout   # default: success
  user_id=int (optional)         # if omitted, uses a demo user (id=1)
Behavior:
  - Upserts a basic template if missing (name: demo_welcome)
  - Ensures default user preferences exist
  - Renders & "sends" via the chosen channel (mock adapters)
  - Persists a NotificationLog
  - Publishes a domain event (notification.sent / .failed)
  - Consumer processes the event (idempotent), acks/NACKs
  - Metrics increment (counters/histograms)
Response:
  { "status":"ok", "log_id":123, "event_id":"...", "mode":"success", ... }
```

Examples:
```bash
# All good
curl -X POST "http://localhost:8000/api/v1/dev/simulate-flow?channel=email&mode=success"

# Random failures to exercise retries/circuit breaker and DLQ
curl -X POST "http://localhost:8000/api/v1/dev/simulate-flow?channel=sms&mode=random_failure"

# Force provider timeout path
curl -X POST "http://localhost:8000/api/v1/dev/simulate-flow?channel=push&mode=timeout"
```

What to observe:
- API 200 response with IDs
- **Service logs** show provider call + result
- **Consumer logs** show event handled (or DLQ on persistent failure)
- `/metrics` counters (e.g., `notification_sent_total`) increased

---

## 🌐 API Reference (Minimal for Demos)

Base URL: `http://localhost:8000`

### Health & Observability
- `GET /health/live` — process is up
- `GET /health/ready` — DB + broker ready
- `GET /health/startup` — app initialized
- `GET /metrics/` — Prometheus metrics
- `GET /api/v1/docs` (`/api/v1/openapi.json`, `/api/v1/redoc`) — API docs

### Templates
- `GET /api/v1/templates?cursor=&limit=`
- `POST /api/v1/templates`
  ```json
    {
      "name": "template 1",
      "subject": "Subject",
      "body": "Some Body",
      "type": "email",
      "variables": {}
    }
  ```
   ```json
    {
     "message": "Template created",
     "template_id": "1"
    }
  ```
- `GET /api/v1/templates/{id}`
- `PUT /api/v1/templates/{id}`
- `DELETE /api/v1/templates/{id}`

### Notifications
- `POST /api/v1/notifications/send`
  ```json
    {
      "user_id": "1",
      "template_id": "<template_id>",
      "type": "email",
      "content": "Hello"
    }
  ```
- `GET /api/v1/notifications/{id}`
- `GET /api/v1/notifications/user/{user_id}?limit=50`
- `PUT /api/v1/notifications/{id}/status`

### User Preferences
- `GET /api/v1/preferences/user/{user_id}`
- `PUT /api/v1/preferences/user/{user_id}`

### Dev Utilities
- `POST /api/v1/dev/simulate-flow` — end‑to‑end demo

> Optional auth: header `X-API-Key: <API_KEY>` (enabled if `API_KEY` is set).

---

## 📈 Metrics (Prometheus)

Key metrics exposed at `/metrics/`:

- `notification_sent_total{type="email|sms|push",status="success|failed"}`
- `notification_sent_duration_seconds{type="...",quantile="0.5|0.9|0.99"}` (histogram/summary)
- `notification_queue_size{queue="high_priority|default"}`
- `notification_error_rate{type="...",error="provider_timeout|circuit_open|..."}`
- `http_server_requests_seconds_bucket{...}` (framework)
- `db_session_active` / `db_query_duration_seconds` (optional)

How to see them:
```bash
curl -s localhost:8000/metrics/ | grep ^notification_ | sort
```

---

## 🔭 Tracing (OpenTelemetry)

- Spans around: request handling, template render, provider send, DB ops, publish/consume
- Trace/Span IDs propagated via HTTP + AMQP headers
- Export via OTLP: set `OTEL_EXPORTER_OTLP_ENDPOINT` (collector URL)

---

## 🧵 Event Streaming (RabbitMQ)

**Event schema** (published on `notifications` exchange):
```json
{
  "event_id": "uuid",
  "event_type": "notification.requested|notification.sent|notification.failed",
  "aggregate_id": "user:{user_id}",
  "user_id": 1,
  "correlation_id": "uuid",
  "causation_id": "uuid",
  "payload": {"log_id":123,"template":"demo_welcome","channel":"email"},
  "metadata": {"provider":"smtp","attempt":1},
  "timestamp": "2025-01-01T00:00:00Z",
  "version": 1
}
```

**Consumer behavior**
- **Idempotent**: de‑dupes by `event_id`
- **Ordering per aggregate**: routing key per `aggregate_id`
- **Exactly‑once (effectively)**: at‑least‑once + idempotent handlers
- **DLQ**: unrecoverable errors are dead‑lettered to `notifications.dlq`

How to observe:
```bash
# Tail logs (consumer + API)
docker compose logs -f

# Publish via simulate-flow (see above) or send directly:
curl -s -X POST http://localhost:8000/api/v1/notifications/send \
  -H "Content-Type: application/json" \
  -d '{"user_id": "1", "template_id": "1", "type": "email", "content": "Hello"}'
```

---

## 🧰 Resilience

- **Health endpoints**: `live`, `ready`, `startup`
- **Graceful shutdown**: finish inflight, close DB/broker, flush metrics
- **Retries + backoff**: provider calls
- **Circuit breaker**: opens on consecutive failures, half‑open probes
- **Bulkhead**: bounded concurrency for provider calls

You can test shutdown:
```bash
docker stop notification-service
# Observe: "Draining in‑flight", "Closed DB sessions", "Flushed metrics"
```

---

## 🗄️ Database

PostgreSQL schema (simplified):
- `notification_templates(id, name unique, subject, body, type, variables, created_at, updated_at)`
- `notification_logs(id, user_id, template_id, type, status, sent_at, error_message, metadata, created_at)`
- `user_preferences(user_id unique, email_enabled, sms_enabled, push_enabled, quiet_hours_start, quiet_hours_end, updated_at)`

Indexes:
- `notification_logs(user_id, created_at desc)`
- `notification_logs(status, type)`
- `notification_templates(name)`

Migrations: **Alembic** in `infra/database/migrations/`.

```bash
docker compose run --rm notification-service alembic revision --autogenerate -m "create tables"
# Example for generating migrations
```
---

## 🧪 Testing

This will run tests and generate a coverage report in the terminal, HTML, and XML formats.


#### Only once:
```bash
docker compose exec -T postgres psql -U postgres -c "CREATE DATABASE notification_service_test;"
``````

#### Run all tests:
```bash
docker compose run --rm -e TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@postgres:5432/notification_service_test" -e DATABASE_URL="postgresql+asyncpg://postgres:postgres@postgres:5432/notification_service_test" notification-service pytest
```

#### Notifications API
- Happy paths (202 on `/notifications/send`) and validation (bad IDs → 400).
- Preference-gated sends (disabled channel → 400).
- Error mapping: provider timeouts → 503, adapter errors → 502, invalid template → 400.
- Status updates, per-user listing, and single-item fetch (404 on not found).
- Events published on created/sent/failed with correct payloads.

#### Templates
- Full CRUD + list.
- Not-found paths return 404; duplicate name guarded.

#### User Preferences
- GET returns enabled flags.
- PUT accepts string quiet-hours (service parses to time), persists correctly.
- 404 on updating non-existent users (API contract), bad IDs → 400.

#### Provider Resilience
- Retry decorator shape (backoff, attempts, rollback on failure).
- Circuit breaker closed/half-open/open behavior.
- Adapter exceptions surfaced/wrapped as expected.

#### Events & Idempotency
- Publish/consume flow exercised; idempotency and DLQ behavior validated.

#### Metrics
- `/metrics` endpoint exposed.
- Counters increment on send success/fail.

#### Health & Readiness
- Liveness/startup/ready endpoints.
- Dependency gating (DB/broker), draining mode blocks readiness.

#### Dev Simulate Flow
- `success` / `random_failure` / `timeout` modes.
- Auto-provisions demo template and prefs; strict input validation.


---

## 🔐 Security (basic)

- Optional **API key** via `X-API-Key` (off by default)
- Minimal PII: user_id only (no emails/phones persisted), provider mocks do not call externals
- Secrets via env (no hardcoding), logs avoid sensitive values

---

## 🗺️ Roadmap (post‑challenge)

- Per‑tenant rate limiting & quotas
- Grafana dashboards + alerts (queue depth, error budget)
- Kafka option + outbox/CDC for cross‑service propagation
- Real providers (SES/Twilio/FCM) behind the existing adapters
- Kubernetes manifests + HPA on CPU/queue depth
```
