"""
Integration tests for API endpoints.
Tests the complete request/response cycle with database.
"""
import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, patch

from main import app
from database.connection import init_db


class MockCache:
    """Simple mock cache for testing"""
    def __init__(self):
        self._data = {}
    
    async def get(self, key: str):
        return self._data.get(key)
    
    async def set(self, key: str, value, ttl: int = None):
        self._data[key] = value
        return True
    
    async def delete(self, key: str):
        return self._data.pop(key, None) is not None
    
    async def exists(self, key: str):
        return key in self._data
    
    async def increment(self, key: str, amount: int = 1):
        current = self._data.get(key, 0)
        self._data[key] = int(current) + amount
        return self._data[key]
    
    async def expire(self, key: str, ttl: int):
        return True
    
    async def close(self):
        pass


@pytest.fixture
async def test_client():
    """Create test client with database setup"""
    # Setup test database
    await init_db()
    
    # Use mock cache for testing
    mock_cache = MockCache()
    
    with patch('utils.dependencies.get_cache', return_value=mock_cache):
        async with AsyncClient(app=app, base_url="http://test") as client:
            yield client


@pytest.fixture
async def sample_template():
    """Create sample template for testing"""
    return {
        "name": "test_welcome_email",
        "subject": "Welcome {user_name}!",
        "body": "Hello {user_name}, welcome to our test service!",
        "type": "email",
        "variables": {"user_name": "string"}
    }


class TestHealthEndpoints:
    """Test health check endpoints"""
    
    @pytest.mark.asyncio
    async def test_health_live(self, test_client):
        """Test liveness probe"""
        response = await test_client.get("/api/v1/health/live")
        assert response.status_code == 200
        
        data = response.json()
        assert data["status"] == "ok"
        assert "message" in data
    
    @pytest.mark.asyncio
    async def test_health_ready(self, test_client):
        """Test readiness probe"""
        response = await test_client.get("/api/v1/health/ready")
        assert response.status_code == 200
        
        data = response.json()
        assert data["status"] == "ok"


class TestTemplateEndpoints:
    """Test template management endpoints"""
    
    @pytest.mark.asyncio
    async def test_create_template(self, test_client, sample_template):
        """Test template creation"""
        response = await test_client.post("/api/v1/templates", json=sample_template)
        assert response.status_code == 201
        
        data = response.json()
        assert data["name"] == sample_template["name"]
        assert data["subject"] == sample_template["subject"]
        assert data["body"] == sample_template["body"]
        assert data["type"] == sample_template["type"]
        assert "id" in data
        assert "created_at" in data
    
    @pytest.mark.asyncio
    async def test_create_template_validation_error(self, test_client):
        """Test template creation with invalid data"""
        invalid_template = {
            "name": "",  # Empty name should fail
            "body": "Test body",
            "type": "invalid_type"  # Invalid type
        }
        
        response = await test_client.post("/api/v1/templates", json=invalid_template)
        assert response.status_code == 422  # Validation error
    
    @pytest.mark.asyncio
    async def test_get_template(self, test_client, sample_template):
        """Test getting template by ID"""
        # First create a template
        create_response = await test_client.post("/api/v1/templates", json=sample_template)
        template_data = create_response.json()
        template_id = template_data["id"]
        
        # Then get it
        response = await test_client.get(f"/api/v1/templates/{template_id}")
        assert response.status_code == 200
        
        data = response.json()
        assert data["id"] == template_id
        assert data["name"] == sample_template["name"]
    
    @pytest.mark.asyncio
    async def test_get_nonexistent_template(self, test_client):
        """Test getting nonexistent template"""
        response = await test_client.get("/api/v1/templates/99999")
        assert response.status_code == 404
    
    @pytest.mark.asyncio
    async def test_list_templates(self, test_client, sample_template):
        """Test listing templates"""
        # Create a few templates
        for i in range(3):
            template = sample_template.copy()
            template["name"] = f"test_template_{i}"
            await test_client.post("/api/v1/templates", json=template)
        
        # List templates
        response = await test_client.get("/api/v1/templates")
        assert response.status_code == 200
        
        data = response.json()
        assert len(data) >= 3
        assert all("name" in template for template in data)
    
    @pytest.mark.asyncio
    async def test_update_template(self, test_client, sample_template):
        """Test template update"""
        # Create template
        create_response = await test_client.post("/api/v1/templates", json=sample_template)
        template_id = create_response.json()["id"]
        
        # Update template
        update_data = {"subject": "Updated Welcome {user_name}!"}
        response = await test_client.put(f"/api/v1/templates/{template_id}", json=update_data)
        assert response.status_code == 200
        
        data = response.json()
        assert data["subject"] == update_data["subject"]
        assert data["body"] == sample_template["body"]  # Unchanged
    
    @pytest.mark.asyncio
    async def test_delete_template(self, test_client, sample_template):
        """Test template deletion"""
        # Create template
        create_response = await test_client.post("/api/v1/templates", json=sample_template)
        template_id = create_response.json()["id"]
        
        # Delete template
        response = await test_client.delete(f"/api/v1/templates/{template_id}")
        assert response.status_code == 204
        
        # Verify it's gone
        get_response = await test_client.get(f"/api/v1/templates/{template_id}")
        assert get_response.status_code == 404


class TestNotificationEndpoints:
    """Test notification sending endpoints"""
    
    @pytest.mark.asyncio
    async def test_send_notification_success(self, test_client, sample_template):
        """Test successful notification sending"""
        # Create template first
        create_response = await test_client.post("/api/v1/templates", json=sample_template)
        assert create_response.status_code == 201
        
        # Mock provider to always succeed
        with patch('adapters.providers.MockNotificationProvider.send_email', new_callable=AsyncMock) as mock_send:
            mock_send.return_value = True
            
            # Send notification
            notification_request = {
                "user_id": 123,
                "template_name": sample_template["name"],
                "context": {"user_name": "John Doe"},
                "priority": "normal"
            }
            
            response = await test_client.post("/api/v1/notifications/send", json=notification_request)
            assert response.status_code == 202
            
            data = response.json()
            assert "id" in data
            assert data["status"] == "sent"
            assert "successfully" in data["message"]
    
    @pytest.mark.asyncio
    async def test_send_notification_template_not_found(self, test_client):
        """Test notification sending with nonexistent template"""
        notification_request = {
            "user_id": 123,
            "template_name": "nonexistent_template",
            "context": {"user_name": "John Doe"}
        }
        
        response = await test_client.post("/api/v1/notifications/send", json=notification_request)
        assert response.status_code == 202  # Accepted but will fail
        
        data = response.json()
        assert data["status"] == "failed"
        assert "not found" in data["message"]
    
    @pytest.mark.asyncio
    async def test_send_notification_validation_error(self, test_client):
        """Test notification sending with invalid data"""
        invalid_request = {
            "user_id": -1,  # Invalid user ID
            "template_name": "",  # Empty template name
            "context": {}
        }
        
        response = await test_client.post("/api/v1/notifications/send", json=invalid_request)
        assert response.status_code == 422  # Validation error
    
    @pytest.mark.asyncio
    async def test_get_notification_status(self, test_client, sample_template):
        """Test getting notification status"""
        # Create template and send notification first
        await test_client.post("/api/v1/templates", json=sample_template)
        
        with patch('adapters.providers.MockNotificationProvider.send_email', new_callable=AsyncMock) as mock_send:
            mock_send.return_value = True
            
            notification_request = {
                "user_id": 123,
                "template_name": sample_template["name"],
                "context": {"user_name": "John Doe"}
            }
            
            send_response = await test_client.post("/api/v1/notifications/send", json=notification_request)
            notification_id = send_response.json()["id"]
            
            # Get notification status
            response = await test_client.get(f"/api/v1/notifications/{notification_id}")
            assert response.status_code == 200
            
            data = response.json()
            assert data["id"] == notification_id
            assert data["user_id"] == 123
            assert data["status"] == "sent"


class TestUserPreferencesEndpoints:
    """Test user preferences endpoints"""
    
    @pytest.mark.asyncio
    async def test_get_user_preferences_default(self, test_client):
        """Test getting default user preferences"""
        user_id = 123
        response = await test_client.get(f"/api/v1/preferences/user/{user_id}")
        assert response.status_code == 200
        
        data = response.json()
        assert data["user_id"] == user_id
        assert data["email_enabled"] == True
        assert data["sms_enabled"] == True
        assert data["push_enabled"] == True
        assert data["max_emails_per_day"] == 10
        assert data["max_sms_per_day"] == 5
    
    @pytest.mark.asyncio
    async def test_update_user_preferences(self, test_client):
        """Test updating user preferences"""
        user_id = 123
        
        # Get default preferences first
        get_response = await test_client.get(f"/api/v1/preferences/user/{user_id}")
        assert get_response.status_code == 200
        
        # Update preferences
        update_data = {
            "email_enabled": False,
            "max_emails_per_day": 5,
            "quiet_hours_start": "22:00",
            "quiet_hours_end": "08:00"
        }
        
        response = await test_client.put(f"/api/v1/preferences/user/{user_id}", json=update_data)
        assert response.status_code == 200
        
        data = response.json()
        assert data["email_enabled"] == False
        assert data["max_emails_per_day"] == 5
        assert data["quiet_hours_start"] == "22:00:00"
        assert data["quiet_hours_end"] == "08:00:00"
        assert data["sms_enabled"] == True  # Unchanged
    
    @pytest.mark.asyncio
    async def test_update_user_preferences_validation_error(self, test_client):
        """Test updating user preferences with invalid data"""
        user_id = 123
        
        invalid_update = {
            "max_emails_per_day": -1,  # Invalid negative value
            "quiet_hours_start": "invalid_time"  # Invalid time format
        }
        
        response = await test_client.put(f"/api/v1/preferences/user/{user_id}", json=invalid_update)
        assert response.status_code == 422  # Validation error


class TestPaginationAndFiltering:
    """Test API pagination and filtering"""
    
    @pytest.mark.asyncio
    async def test_template_pagination(self, test_client):
        """Test template pagination"""
        # Create 15 templates
        for i in range(15):
            template = {
                "name": f"template_{i:02d}",
                "body": f"Template {i} body",
                "type": "email"
            }
            await test_client.post("/api/v1/templates", json=template)
        
        # Test first page
        response = await test_client.get("/api/v1/templates?limit=5&offset=0")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 5
        
        # Test second page
        response = await test_client.get("/api/v1/templates?limit=5&offset=5")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 5
    
    @pytest.mark.asyncio
    async def test_user_notifications_filtering(self, test_client, sample_template):
        """Test user notifications with filtering"""
        # Create template and send notifications
        await test_client.post("/api/v1/templates", json=sample_template)
        
        user_id = 123
        for i in range(3):
            notification_request = {
                "user_id": user_id,
                "template_name": sample_template["name"],
                "context": {"user_name": f"User {i}"}
            }
            await test_client.post("/api/v1/notifications/send", json=notification_request)
        
        # Get user notifications without filter
        response = await test_client.get(f"/api/v1/notifications/user/{user_id}")
        assert response.status_code == 200
        
        data = response.json()
        assert len(data["notifications"]) >= 3
        assert data["total"] >= 3
        assert data["limit"] == 50  # Default
        assert data["offset"] == 0
        
        # Get with pagination
        response = await test_client.get(f"/api/v1/notifications/user/{user_id}?limit=2&offset=0")
        assert response.status_code == 200
        
        data = response.json()
        assert len(data["notifications"]) == 2
        assert data["limit"] == 2