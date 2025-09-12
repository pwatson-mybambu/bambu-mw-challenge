"""
Test client fixture for API integration tests.
"""

import pytest
from fastapi.testclient import TestClient
from fastapi import FastAPI, Depends
from unittest.mock import patch

from main import build_app
from infra.database.connection import get_db_session


@pytest.fixture
def app(override_get_db_session):
    """Create a FastAPI app for testing."""
    app = build_app()
    
    # Override the database session dependency
    app.dependency_overrides[get_db_session] = override_get_db_session
    
    # Override the event publisher to avoid actual RabbitMQ calls
    with patch("events.publisher.get_publisher_from_env") as mock_get_publisher:
        from tests.conftest import mock_event_publisher
        mock_get_publisher.return_value = mock_event_publisher()
        
        yield app


@pytest.fixture
def client(app):
    """Create a test client for the FastAPI app."""
    with TestClient(app) as client:
        yield client