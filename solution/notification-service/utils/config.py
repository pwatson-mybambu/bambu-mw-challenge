"""
Simple configuration for notification service.
"""
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Essential application settings"""
    
    # Core services
    database_url: str = Field(
        default="postgresql+asyncpg://bambu_user:bambu_pass@localhost:5432/notification_service",
        env="DATABASE_URL"
    )
    redis_url: str = Field(
        default="redis://localhost:6379/0", 
        env="REDIS_URL"
    )
    
    # External providers (use mock if not provided)
    sendgrid_api_key: Optional[str] = Field(default=None, env="SENDGRID_API_KEY")
    twilio_account_sid: Optional[str] = Field(default=None, env="TWILIO_ACCOUNT_SID")
    twilio_auth_token: Optional[str] = Field(default=None, env="TWILIO_AUTH_TOKEN")
    twilio_from_number: Optional[str] = Field(default=None, env="TWILIO_FROM_NUMBER")
    firebase_credentials_path: Optional[str] = Field(default=None, env="FIREBASE_CREDENTIALS_PATH")
    
    # API settings
    api_title: str = Field(default="Notification Service API", env="API_TITLE")
    api_version: str = Field(default="1.0.0", env="API_VERSION")
    api_description: str = Field(
        default="""Microservice for handling email, SMS, and push notifications.

## Quick Start Testing

This service uses mock providers by default, so you can test immediately without external API keys.

### Test Flow:
1. **Send Notification**: `POST /api/v1/notifications/send` with:
   ```json
   {
     "user_id": 123,
     "template_name": "welcome_email",
     "context": {"user_name": "John Doe"}
   }
   ```
2. **Check Status**: Use the returned notification ID with `GET /api/v1/notifications/{id}`
3. **View User History**: `GET /api/v1/notifications/user/123`

### Mock Users & Templates:
- Any `user_id` works (e.g., 123, 456, 789)
- Mock templates: `"welcome_email"`, `"password_reset"`, `"order_confirmation"`
- All notification types supported: email, SMS, push

The service will simulate successful delivery without requiring real email/SMS services.""",
        env="API_DESCRIPTION"
    )
    
    # Basic settings
    debug: bool = Field(default=False, env="DEBUG")
    testing: bool = Field(default=False, env="TESTING")

    class Config:
        env_file = ".env"


# Simple singleton
_settings = None

def get_settings() -> Settings:
    """Get settings instance"""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings