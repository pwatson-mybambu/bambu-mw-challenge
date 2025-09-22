"""
Integration tests for the template API endpoints.
"""

import pytest
from fastapi.testclient import TestClient

from core.models import NotificationType


def test_list_templates(client, sample_template):
    """Test listing templates."""
    # Send the request
    response = client.get("/api/v1/templates")
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert len(response.json()["items"]) == 1
    assert response.json()["items"][0]["id"] == str(sample_template.id)
    assert response.json()["items"][0]["name"] == sample_template.name


def test_list_templates_empty(client, notification_template_repo):
    """Test listing templates when there are none."""
    # Delete all templates
    templates = notification_template_repo.get_all()
    for template in templates:
        notification_template_repo.delete(template.id)
    
    # Send the request
    response = client.get("/api/v1/templates")
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert len(response.json()["items"]) == 0


def test_create_template(client):
    """Test creating a template."""
    # Prepare the request payload
    payload = {
        "name": "test_template",
        "subject": "Test Subject",
        "body": "Hello, {{name}}!",
        "type": NotificationType.EMAIL.value,
        "variables": {"name": "string"}
    }
    
    # Send the request
    response = client.post("/api/v1/templates", json=payload)
    
    # Verify the response
    assert response.status_code == 201
    assert "template_id" in response.json()
    assert "message" in response.json()
    assert "Template created" in response.json()["message"]


def test_create_template_duplicate_name(client, sample_template):
    """Test creating a template with a duplicate name."""
    # Prepare the request payload with the same name as the sample template
    payload = {
        "name": sample_template.name,
        "subject": "Test Subject",
        "body": "Hello, {{name}}!",
        "type": NotificationType.EMAIL.value,
        "variables": {"name": "string"}
    }
    
    # Send the request
    response = client.post("/api/v1/templates", json=payload)
    
    # Verify the response
    assert response.status_code == 500  # SQLAlchemy will raise an IntegrityError


def test_get_template(client, sample_template):
    """Test getting a template by ID."""
    # Send the request
    response = client.get(f"/api/v1/templates/{sample_template.id}")
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["id"] == str(sample_template.id)
    assert response.json()["name"] == sample_template.name
    assert response.json()["subject"] == sample_template.subject
    assert response.json()["body"] == sample_template.body
    assert response.json()["type"] == sample_template.type.value


def test_get_template_not_found(client):
    """Test getting a template that doesn't exist."""
    # Send the request with a non-existent ID
    response = client.get("/api/v1/templates/999")
    
    # Verify the response
    assert response.status_code == 404
    assert "Template not found" in response.json()["detail"]


def test_get_template_invalid_id(client):
    """Test getting a template with an invalid ID."""
    # Send the request with an invalid ID
    response = client.get("/api/v1/templates/invalid")
    
    # Verify the response
    assert response.status_code == 400
    assert "`id` must be an integer" in response.json()["detail"]


def test_update_template(client, sample_template):
    """Test updating a template."""
    # Prepare the request payload
    payload = {
        "subject": "Updated Subject",
        "body": "Updated body"
    }
    
    # Send the request
    response = client.put(f"/api/v1/templates/{sample_template.id}", json=payload)
    
    # Verify the response
    assert response.status_code == 200
    assert response.json()["template_id"] == str(sample_template.id)
    assert "Template updated" in response.json()["message"]
    
    # Verify the template was updated
    updated_response = client.get(f"/api/v1/templates/{sample_template.id}")
    assert updated_response.json()["subject"] == payload["subject"]
    assert updated_response.json()["body"] == payload["body"]
    assert updated_response.json()["name"] == sample_template.name  # Unchanged


def test_update_template_not_found(client):
    """Test updating a template that doesn't exist."""
    # Prepare the request payload
    payload = {
        "subject": "Updated Subject",
        "body": "Updated body"
    }
    
    # Send the request with a non-existent ID
    response = client.put("/api/v1/templates/999", json=payload)
    
    # Verify the response
    assert response.status_code == 404
    assert "Template not found" in response.json()["detail"]


def test_update_template_invalid_id(client):
    """Test updating a template with an invalid ID."""
    # Prepare the request payload
    payload = {
        "subject": "Updated Subject",
        "body": "Updated body"
    }
    
    # Send the request with an invalid ID
    response = client.put("/api/v1/templates/invalid", json=payload)
    
    # Verify the response
    assert response.status_code == 400
    assert "`id` must be an integer" in response.json()["detail"]


def test_delete_template(client, sample_template):
    """Test deleting a template."""
    # Send the request
    response = client.delete(f"/api/v1/templates/{sample_template.id}")
    
    # Verify the response
    assert response.status_code == 204
    
    # Verify the template was deleted
    get_response = client.get(f"/api/v1/templates/{sample_template.id}")
    assert get_response.status_code == 404


def test_delete_template_not_found(client):
    """Test deleting a template that doesn't exist."""
    # Send the request with a non-existent ID
    response = client.delete("/api/v1/templates/999")
    
    # Verify the response
    assert response.status_code == 404
    assert "Template not found" in response.json()["detail"]


def test_delete_template_invalid_id(client):
    """Test deleting a template with an invalid ID."""
    # Send the request with an invalid ID
    response = client.delete("/api/v1/templates/invalid")
    
    # Verify the response
    assert response.status_code == 400
    assert "`id` must be an integer" in response.json()["detail"]