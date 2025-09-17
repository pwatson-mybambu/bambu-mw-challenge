# System Diagrams

## Current vs Proposed Architecture

### Current Monolithic (context)
![img_1.png](images/img_1.png)
```mermaid
graph TD
  Client --> Monolith
  Monolith --> DB[DB]
  Monolith --> Email[Email Provider]
  Monolith --> SMS[SMS Provider]
  Monolith --> Push[Push Provider]

  subgraph Monolith
    C[Controllers]
    S[Services]
    A[Adapters]
  end
```

### Target Microservice (this project)
![img_2.png](images/img_2.png)
```mermaid
graph TD
  Client --> API[Notification Service / FastAPI]

  subgraph Notification_Service
    APIL[API Layer]
    Core[Core (Services, Repos)]
    Adp[Adapters]
    Ev[Events (Publisher)]
    Data[Data Access]
  end

  API -->|async SQLAlchemy| DB[(PostgreSQL)]
  API -->|publish| EX[(RabbitMQ: notifications)]
  EX -->|consume| Worker[Event Consumer]
  EX -.->|dead-letter| DLQ[(notifications.dlq)]
  Worker -->|idempotency store| Store[(processed_events DB)]

  API --> SMTP[Email (SMTP mock)]
  API --> TW[SMS (Twilio mock)]
  API --> FB[Push (Firebase mock)]
```
## Key Sequence Flows

### Send Notification
![img_3.png](images/img_3.png)
```mermaid
sequenceDiagram
  participant C as Client
  participant API as API Layer
  participant S as Service
  participant R as Repos
  participant DB as DB
  participant AD as Adapter
  participant PUB as Publisher
  participant MQ as RabbitMQ

  C->>API: POST /notifications/send
  API->>S: send_notification()

  S->>R: get_user_preferences()
  R->>DB: SELECT
  DB-->>R: prefs
  R-->>S: prefs

  S->>R: get_template()
  R->>DB: SELECT
  DB-->>R: template
  R-->>S: template

  S->>R: create_notification_log(PENDING)
  R->>DB: INSERT
  DB-->>R: id
  R-->>S: log

  S->>PUB: publish(notification.created)
  PUB->>MQ: topic publish

  S->>AD: dispatch via SMTP/Twilio/Firebase
  alt success
    S->>R: update_notification_status(SENT)
    S->>PUB: publish(notification.sent)
  else failure / breaker open
    S->>R: update_notification_status(FAILED)
    S->>PUB: publish(notification.failed)
  end

  PUB->>MQ: topic publish
  S-->>API: 202 Accepted (id)
```

### Update User Preferences
![img_4.png](images/img_4.png)
```mermaid
sequenceDiagram
  participant C as Client
  participant API as API Layer
  participant S as Pref Service
  participant R as Repo
  participant DB as DB
  participant PUB as Publisher
  participant MQ as RabbitMQ

  C->>API: PUT /preferences/user/{id}
  API->>S: update_user_preferences()
  S->>R: get_by_user_id() / upsert()
  R->>DB: SELECT / INSERT or UPDATE
  DB-->>R: row
  R-->>S: prefs

  S->>PUB: publish(preference.updated)
  PUB->>MQ: topic publish
  S-->>API: 200 OK
```

## Database Schema
![img_5.png](images/img_5.png)
```mermaid
erDiagram
  notification_templates {
    INT id PK
    VARCHAR(100) name UK
    VARCHAR(255) subject
    TEXT body
    ENUM notification_type type
    JSON variables
    TIMESTAMP created_at
    TIMESTAMP updated_at
  }

  notification_logs {
    INT id PK
    INT user_id
    INT template_id FK
    ENUM notification_type type
    ENUM notification_status status
    TEXT content
    TIMESTAMP sent_at
    TEXT error_message
    JSON meta_data
    TIMESTAMP created_at
  }

  user_preferences {
    INT id PK
    INT user_id UK
    BOOLEAN email_enabled
    BOOLEAN sms_enabled
    BOOLEAN push_enabled
    TIME quiet_hours_start
    TIME quiet_hours_end
    TIMESTAMP updated_at
  }

  notification_logs }o--|| notification_templates : "uses"
```
