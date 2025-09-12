"""
Integration tests for the health endpoints.
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch


def test_root_endpoint(client):
    """Test the root endpoint."""
    response = client.get("/")
    
    assert response.status_code == 200
    assert "message" in response.json()
    assert "Welcome to the Notification Service API" in response.json()["message"]
    assert "docs" in response.json()
    assert "redoc" in response.json()


def test_liveness_endpoint(client):
    """Test the liveness endpoint."""
    response = client.get("/health/live")
    
    assert response.status_code == 200
    assert response.json()["status"] == "alive"


def test_startup_endpoint_success(client):
    """Test the startup endpoint when startup is complete."""
    # The app fixture in conftest.py should have startup_complete set to True
    response = client.get("/health/startup")
    
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_startup_endpoint_not_ready(client, app):
    """Test the startup endpoint when startup is not complete."""
    # Temporarily set startup_complete to False
    original_value = app.state.startup_complete
    app.state.startup_complete = False
    
    response = client.get("/health/startup")
    
    # Restore the original value
    app.state.startup_complete = original_value
    
    assert response.status_code == 503
    assert response.json()["status"] == "starting"


def test_readiness_endpoint_success(client):
    """Test the readiness endpoint when all dependencies are available."""
    # Mock the _tcp_ping function to return success for all dependencies
    with patch("main._tcp_ping", return_value=(True, "ok")):
        response = client.get("/health/ready")
        
        assert response.status_code == 200
        assert response.json()["status"] == "ready"
        assert "checks" in response.json()
        assert response.json()["checks"]["database"]["ok"] is True
        assert response.json()["checks"]["event_broker"]["ok"] is True


def test_readiness_endpoint_database_failure(client):
    """Test the readiness endpoint when the database is unavailable."""
    # Mock the _tcp_ping function to return failure for database and success for broker
    def mock_tcp_ping(host, port, timeout=1.5):
        if host == "postgres":
            return False, "Connection refused"
        return True, "ok"
    
    with patch("main._tcp_ping", side_effect=mock_tcp_ping):
        response = client.get("/health/ready")
        
        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"
        assert "checks" in response.json()
        assert response.json()["checks"]["database"]["ok"] is False
        assert response.json()["checks"]["event_broker"]["ok"] is True


def test_readiness_endpoint_broker_failure(client):
    """Test the readiness endpoint when the event broker is unavailable."""
    # Mock the _tcp_ping function to return success for database and failure for broker
    def mock_tcp_ping(host, port, timeout=1.5):
        if host == "rabbitmq":
            return False, "Connection refused"
        return True, "ok"
    
    with patch("main._tcp_ping", side_effect=mock_tcp_ping):
        response = client.get("/health/ready")
        
        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"
        assert "checks" in response.json()
        assert response.json()["checks"]["database"]["ok"] is True
        assert response.json()["checks"]["event_broker"]["ok"] is False


def test_readiness_endpoint_all_failures(client):
    """Test the readiness endpoint when all dependencies are unavailable."""
    # Mock the _tcp_ping function to return failure for all dependencies
    with patch("main._tcp_ping", return_value=(False, "Connection refused")):
        response = client.get("/health/ready")
        
        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"
        assert "checks" in response.json()
        assert response.json()["checks"]["database"]["ok"] is False
        assert response.json()["checks"]["event_broker"]["ok"] is False


def test_readiness_endpoint_draining(client, app):
    """Test the readiness endpoint when the application is draining."""
    # Temporarily set draining to True
    original_draining = app.state.draining
    original_accepting = app.state.accepting_traffic
    app.state.draining = True
    app.state.accepting_traffic = False
    
    response = client.get("/health/ready")
    
    # Restore the original values
    app.state.draining = original_draining
    app.state.accepting_traffic = original_accepting
    
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert "reason" in response.json()
    assert "draining_or_not_accepting_traffic" in response.json()["reason"]