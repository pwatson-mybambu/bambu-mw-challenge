# Architecture Documentation

## Overview
The Notification Service is a containerized microservice that follows clean architecture principles. It delivers notifications across **Email (SMTP)**, **SMS (Twilio)**, and **Push (Firebase)** with templating, user preferences, delivery logging, and event publishing to RabbitMQ. External integrations are **simulated** (non-networked) per the challenge requirements.

## Architectural Principles
1. **Separation of Concerns** — clear layering: API / Core / Data / Adapters / Events.
2. **Dependency Inversion** — API depends on service/repository abstractions rather than concrete infra.
3. **Single Responsibility** — each module focuses on one job.
4. **Open/Closed** — extend via new adapters/handlers without modifying core flows.
5. **Interface Segregation** — repositories and adapters expose narrow, targeted interfaces.

## Architecture Layers

### API Layer
Handles HTTP I/O, routing, and validation (FastAPI).
- `api/v1/routes.py` — endpoints with **dependency factories** (`get_notification_service`, `get_user_pref_service`) to inject `AsyncSession` cleanly and avoid type-resolution issues.
- `api/v1/schemas.py` — Pydantic request/response models and enums.
- `api/v1/middleware.py` — lightweight **Auth**, **RateLimit**, and **Request Logging** middleware.

**Notes**
- Health endpoint provided for liveness.

### Core Layer
Encapsulates business rules and domain modeling.
- `core/models.py` — SQLAlchemy ORM models:
  - `NotificationTemplate`, `NotificationLog`, `UserPreference`.
  - Postgres **ENUM** types: `notification_type (email|sms|push)` and `notification_status (pending|sent|failed|bounced)`; schema aligns with **lowercase** enum values.
- `core/repositories.py` — repository pattern (`BaseRepository` + model-specific repos) to abstract persistence.
- `core/services.py` — use cases and orchestration:
  - `NotificationService` — template CRUD, queue/send notifications, status updates, and event publishing.
  - `UserPreferenceService` — per-user preference management.
  - **Resilience**: `CircuitBreaker` and `retry` (exponential backoff) around adapter calls; best-effort `session.rollback()` on failures to keep retries healthy.

### Infrastructure Layer
Owns database connectivity, schema evolution, and observability.
- `infra/database/connection.py` — async engine/session (SQLAlchemy + asyncpg), connection pool tuning suitable for async workloads.
- `infra/database/migrations/` — Alembic migrations defining tables and creating Postgres **ENUM** types used by the models.
- `infra/telemetry.py` — Prometheus metrics and OpenTelemetry tracing for observability.

### Adapter Layer (Simulated)
Encapsulates external provider integrations behind minimal, simulated implementations.
- `adapters/email.py` — **SMTP** email adapter: logs intent, returns fake provider response.
- `adapters/sms.py` — **Twilio** SMS adapter: logs intent, returns fake provider response.
- `adapters/push.py` — **Firebase** push adapter: logs intent, returns fake provider response.

Adapters are invoked by `NotificationService` based on `NotificationType`, after optional template expansion.

### Event Layer
Asynchronous domain events for loose coupling.
- `events/publisher.py` — RabbitMQ publisher (via `pika`) to a durable **topic** exchange `notifications`. Typical routing keys:
  - `notification.created`, `notification.sent`, `notification.failed`
  - `preference.updated`
- `events/consumer.py` — minimal scaffold for subscribing workers (optional in this challenge).

## Integration Patterns

### Circuit Breaker
Protects the system from cascading failures in downstream adapters.
- States: `closed`, `open`, `half-open`.
- Configurable thresholds and timeouts.
- Applied around adapter dispatch in `NotificationService`.

### Retry with Exponential Backoff
Mitigates transient faults.
- Decorator with `max_attempts`, `backoff_factor`, `max_delay`.
- Performs best-effort SQLAlchemy `session.rollback()` between attempts.

### Event-Driven Communication
Domain events emitted to RabbitMQ enable asynchronous processing and decoupling.
- Exchange: `notifications` (topic, durable).
- Routing keys reflect domain actions (created/sent/failed/updated).

### Repository Pattern
Abstracts persistence concerns and provides a collection-like interface for aggregates.
- Shared CRUD in `BaseRepository`.
- Targeted queries in specialized repositories (e.g., `get_by_user_id` for logs).

## Database Schema

**Tables**
1. `notification_templates` — `name`, `subject`, `body`, `type`, `variables`, timestamps.
2. `notification_logs` — `user_id`, `template_id`, `type`, `status`, `content`, `sent_at`, `error_message`, `created_at` (index on `(user_id, created_at)`).
3. `user_preferences` — per-user channel toggles, optional quiet hours (paired constraint), `updated_at`.

**ENUM Types (Postgres)**
- `notification_type`: `email | sms | push`
- `notification_status`: `pending | sent | failed | bounced`

Migrations create ENUMs and ensure model columns use those types.

## API Design (High-Level)

**Notifications**
- Send (enqueue/dispatch simulated), get by id, list by user (paginated), update status.

**Templates**
- CRUD with pagination on list.

**User Preferences**
- Get and upsert per user.

The API follows REST resource modeling with clear separation of concerns between commands (mutations) and queries.

## Security & Resilience

**Security**
- Authentication middleware is a placeholder for JWT integration.
- Rate limiting middleware surfaces headers and can be backed by a shared store.

**Resilience**
- Adapter calls wrapped with retry + circuit breaker.
- Errors mapped to appropriate HTTP responses at the API boundary.
- Service publishes failure events for downstream handling.

## Observability
- Centralized logging configuration (stdout) for application, adapters, and event publisher.
- Health endpoint suitable for container liveness probes; deeper readiness checks can include DB/broker if required.

## Scalability
- Async I/O (FastAPI, SQLAlchemy async) for high concurrency.
- Stateless service enabling horizontal scaling.
- Connection pooling and message broker for decoupled workloads.

## Technology Choices
- **FastAPI** (with Uvicorn), **Pydantic**
- **SQLAlchemy (async)** + **asyncpg**, **Alembic**
- **Postgres**
- **RabbitMQ** (publisher via **pika**)
- **Docker / docker-compose**
- **Pytest**

## Trade-offs & Decisions
- **Async** for throughput vs. added complexity in flow control and testing.
- **ORM** for maintainability vs. raw SQL performance.
- **REST** for simplicity and tooling vs. GraphQL flexibility.
- **Single-provider adapters** (SMTP/Twilio/Firebase) to minimize configuration surface and keep the challenge focused.
- **RabbitMQ-only** eventing (no Kafka) to reduce operational overhead while preserving decoupling.
