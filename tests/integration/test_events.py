"""
Integration tests for event publishing and consuming.
"""

import pytest
from unittest.mock import patch, MagicMock
import json

from events.publisher import EventPublisher
from events.consumer import EventConsumer


def test_event_publisher_initialization():
    """Test that the event publisher initializes correctly."""
    publisher = EventPublisher(broker_url="memory://", exchange="test_exchange")

    assert publisher.broker_url == "memory://"
    assert publisher.exchange == "test_exchange"
    assert publisher.exchange_type == "topic"
    assert publisher.persistent is True


def test_event_publisher_publish(mock_event_publisher):
    """Test that the event publisher publishes events correctly."""
    # Use the mock publisher from fixtures
    payload = {
        "user_id": 123,
        "notification_id": 456,
        "type": "email"
    }

    result = mock_event_publisher.publish("notification.sent", payload)

    assert result["ok"] is True
    assert "message_id" in result
    assert result["exchange"] == "test"
    assert result["routing_key"] == "notification.sent"

    # Check that the event was published
    assert len(mock_event_publisher.published_events) == 1
    published = mock_event_publisher.published_events[0]
    assert published["routing_key"] == "notification.sent"
    assert published["payload"]["user_id"] == 123
    assert published["payload"]["notification_id"] == 456
    assert published["payload"]["type"] == "email"


def test_event_publisher_with_headers(mock_event_publisher):
    """Test that the event publisher handles headers correctly."""
    payload = {"user_id": 123}
    headers = {"x-correlation-id": "test-correlation-id"}

    mock_event_publisher.publish("notification.sent", payload, headers=headers)

    published = mock_event_publisher.published_events[0]
    assert published["kwargs"]["headers"] == headers


def test_event_consumer_initialization():
    """Test that the event consumer initializes correctly."""
    consumer = EventConsumer(
        broker_url="memory://",
        exchange="test_exchange",
        queue="test_queue",
        binding_keys=["notification.#"],
        prefetch=5,
        use_dlq=True
    )

    assert consumer.broker_url == "memory://"
    assert consumer.exchange == "test_exchange"
    assert consumer.queue == "test_queue"
    assert consumer.binding_keys == ["notification.#"]
    assert consumer.prefetch == 5
    assert consumer.use_dlq is True
    assert consumer.dlq == "test_queue.dlq"


def test_event_consumer_handler_registration():
    """Test that handlers can be registered with the consumer."""
    consumer = EventConsumer(broker_url="memory://")

    # Define a handler function
    def test_handler(event):
        pass

    # Register the handler
    consumer.register_handler("notification.sent", test_handler)

    # Verify the handler was registered
    assert "notification.sent" in consumer._handlers
    assert consumer._handlers["notification.sent"] == test_handler


@pytest.mark.asyncio
async def test_event_consumer_message_processing():
    """Test that the consumer processes messages correctly."""
    consumer = EventConsumer(broker_url="memory://")

    # Mock the database session
    consumer.db_session = MagicMock()
    consumer.processed_events = set()

    # Create a mock handler
    handler_called = False
    test_event = None

    def test_handler(event):
        nonlocal handler_called, test_event
        handler_called = True
        test_event = event

    # Register the handler
    consumer.register_handler("notification.sent", test_handler)

    # Create a mock message with a unique event ID for this test
    envelope = {
        "event_id": "test-event-id-message-processing",
        "event_type": "notification.sent",
        "payload": {
            "user_id": 123,
            "notification_id": 456
        }
    }

    # Mock the channel and method
    channel = MagicMock()
    method = MagicMock()
    method.delivery_tag = "test-tag"
    properties = MagicMock()

    # Process the message
    await consumer._on_message(
        channel, 
        method, 
        properties, 
        json.dumps(envelope).encode("utf-8")
    )

    # Verify the handler was called
    assert handler_called is True
    assert test_event == envelope

    # Verify the message was acknowledged
    channel.basic_ack.assert_called_once_with(delivery_tag="test-tag")

    # Verify the event was marked as processed
    assert "test-event-id-message-processing" in consumer.processed_events


@pytest.mark.asyncio
async def test_event_consumer_duplicate_message():
    """Test that the consumer handles duplicate messages correctly."""
    consumer = EventConsumer(broker_url="memory://")

    # Mock the database session
    consumer.db_session = MagicMock()

    # Add the event ID to processed events
    consumer.processed_events = {"test-event-id"}

    # Create a mock handler
    handler_called = False

    def test_handler(event):
        nonlocal handler_called
        handler_called = True

    # Register the handler
    consumer.register_handler("notification.sent", test_handler)

    # Create a mock message with the same event ID
    envelope = {
        "event_id": "test-event-id",
        "event_type": "notification.sent",
        "payload": {
            "user_id": 123,
            "notification_id": 456
        }
    }

    # Mock the channel and method
    channel = MagicMock()
    method = MagicMock()
    method.delivery_tag = "test-tag"
    properties = MagicMock()

    # Process the message
    await consumer._on_message(
        channel, 
        method, 
        properties, 
        json.dumps(envelope).encode("utf-8")
    )

    # Verify the handler was NOT called (duplicate message)
    assert handler_called is False

    # Verify the message was acknowledged
    channel.basic_ack.assert_called_once_with(delivery_tag="test-tag")


@pytest.mark.asyncio
async def test_event_consumer_error_handling():
    """Test that the consumer handles errors correctly."""
    consumer = EventConsumer(broker_url="memory://")

    # Mock the database session
    consumer.db_session = MagicMock()
    consumer.processed_events = set()

    # Create a mock handler that raises an exception
    def test_handler(event):
        raise ValueError("Test error")

    # Register the handler
    consumer.register_handler("notification.sent", test_handler)

    # Create a mock message with a unique event ID for this test
    envelope = {
        "event_id": "test-event-id-error-handling",
        "event_type": "notification.sent",
        "payload": {
            "user_id": 123,
            "notification_id": 456
        }
    }

    # Mock the channel and method
    channel = MagicMock()
    method = MagicMock()
    method.delivery_tag = "test-tag"
    properties = MagicMock()

    # Process the message
    await consumer._on_message(
        channel, 
        method, 
        properties, 
        json.dumps(envelope).encode("utf-8")
    )

    # Verify the message was negatively acknowledged
    channel.basic_nack.assert_called_once_with(delivery_tag="test-tag", requeue=False)

    # Verify the event was NOT marked as processed
    assert "test-event-id-error-handling" not in consumer.processed_events
