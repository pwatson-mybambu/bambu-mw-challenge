# Notification Service

A microservice for managing notifications, templates, and user preferences. This service provides a scalable, maintainable solution for sending notifications across multiple channels (email, SMS, push) with support for templating, user preferences, and delivery tracking.

## Features

- REST API for managing notifications, templates, and user preferences
- Multi-channel notification delivery (email, SMS, push)
- Template-based content generation with variable substitution
- User preference management for notification opt-in/opt-out
- Notification status tracking and history
- Asynchronous processing with event-driven architecture
- Resilient external service integration with circuit breaker and retry patterns
- Comprehensive API documentation with OpenAPI/Swagger
- Docker and Docker Compose support for easy deployment
- Database migrations for schema evolution
- Robust error handling and logging
- Authentication and rate limiting
- Comprehensive test coverage

## API Endpoints

### Notification Management
- `POST /api/v1/notifications/send` - Send a notification
- `GET /api/v1/notifications/{id}` - Get notification details
- `GET /api/v1/notifications/user/{user_id}` - List user notifications
- `PUT /api/v1/notifications/{id}/status` - Update notification status

### Template Management
- `GET /api/v1/templates` - List all templates
- `POST /api/v1/templates` - Create new template
- `GET /api/v1/templates/{id}` - Get template details
- `PUT /api/v1/templates/{id}` - Update template
- `DELETE /api/v1/templates/{id}` - Delete template

### User Preferences
- `GET /api/v1/preferences/user/{user_id}` - Get user preferences
- `PUT /api/v1/preferences/user/{user_id}` - Update preferences

## Architecture

The notification service follows a clean architecture approach with clear separation of concerns:

- **API Layer**: Handles HTTP requests/responses, input validation, and routing
- **Core Layer**: Contains business logic, domain models, and use cases
- **Data Access Layer**: Manages database operations through repositories
- **Adapter Layer**: Integrates with external services (email, SMS, push providers)
- **Event Layer**: Handles asynchronous communication through events

### Integration Patterns

The service implements several integration patterns for resilience and scalability:

1. **Circuit Breaker Pattern**: Prevents cascading failures when external services are down
2. **Retry with Exponential Backoff**: Automatically retries failed operations with increasing delays
3. **Event-Driven Communication**: Uses events for asynchronous processing and loose coupling
4. **Repository Pattern**: Abstracts data access operations from business logic

## Getting Started

### Prerequisites

- Docker
- Docker Compose

### Environment Configuration

The service uses environment variables for configuration. Create a `.env` file in the root directory with the following variables:

```
# --- Database ---
DB_HOST=postgres
DB_PORT=5432
DB_NAME=notification_service
DB_USER=postgres
DB_PASSWORD=postgres

# --- Email (SMTP) ---
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_USERNAME=user@example.com
EMAIL_PASSWORD=password
EMAIL_FROM=notifications@example.com

# --- SMS (Twilio) ---
SMS_ACCOUNT_SID=your_account_sid
SMS_AUTH_TOKEN=your_auth_token
SMS_FROM_NUMBER=+15551234567

# --- Push (Firebase) ---
FIREBASE_API_KEY=your_api_key

# --- Event Broker (RabbitMQ) ---
EVENT_BROKER_URL=amqp://guest:guest@rabbitmq:5672/

```

### Running the Application

Run the application using Docker Compose:

```bash
docker compose up -d --build
```

- Access the API at http://localhost:8000
- Access the Swagger documentation at http://localhost:8000/api/docs

### Database migrations

Generate migrations from models (only needed if changes done to models):

```bash
docker compose run --rm notification-service alembic revision --autogenerate -m "create tables"
```

Run migrations (needed for creating tables on docker postgresl)

```bash
docker compose run --rm notification-service alembic upgrade head
```

4. Access the API at http://localhost:8000
5. Access the Swagger documentation at http://localhost:8000/api/docs


### Running Tests

To run the tests and generate a coverage report:

#### Only once:
```bash
docker compose exec -T postgres psql -U postgres -c "CREATE DATABASE notification_service_test;"
``````

#### Run all tests:
```bash
docker compose run --rm -e TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@postgres:5432/notification_service_test" notification-service pytest
```

#### Common variants

Only unit tests:
```bash
docker compose run --rm -e TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@postgres:5432/notification_service_test" notification-service pytest tests/unit
```

Only integration tests:
```bash
docker compose run --rm -e TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@postgres:5432/notification_service_test" notification-service pytest tests/integration
```

Single test/file:
```bash
docker compose run --rm -e TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@postgres:5432/notification_service_test" notification-service pytest tests/integration/test_api.py::TestHealthEndpoint::test_health_check
```

This will run all tests and generate a coverage report in the terminal, HTML, and XML formats.


## API Usage Examples

### Creating a Template

```bash
curl -X POST "http://localhost:8000/api/v1/templates" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Welcome Email",
    "subject": "Welcome to our service",
    "body": "Hello, {{name}}! Welcome to our service.",
    "type": "email",
    "variables": {
      "name": "string"
    }
  }'
```

### Updating User Preferences

```bash
curl -X PUT "http://localhost:8000/api/v1/preferences/user/123" \
  -H "Content-Type: application/json" \
  -d '{
    "email_enabled": true,
    "sms_enabled": false,
    "push_enabled": true
  }'
```

### Sending a Notification

```bash
curl -X POST "http://localhost:8000/api/v1/notifications/send" \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "123",
    "template_id": "welcome_email",
    "type": "email",
    "content": "Welcome to our service!"
  }'
```
