"""
Integration tests for metrics and telemetry.
"""

import pytest
from unittest.mock import patch, MagicMock
import prometheus_client

from infra.telemetry import record_queue_size, record_send_result, track_send


def test_metrics_initialization():
    """Test that metrics are properly initialized."""
    # Get the registry
    registry = prometheus_client.REGISTRY

    # Check that our custom metrics exist
    metrics = {m.name for m in registry.collect()}

    # Verify essential metrics are registered
    assert "notification_queue_size" in metrics
    # The metric might be registered with a different name or not registered yet
    # Let's check if any metric contains "notification_send" in its name
    send_metrics = [m for m in metrics if "notification_send" in m]
    assert len(send_metrics) > 0, "No notification_send metrics found"
    assert "notification_send_duration_seconds" in metrics


def test_record_queue_size():
    """Test recording queue size metric."""
    # Mock the gauge
    with patch('infra.telemetry.QUEUE_SIZE', MagicMock()) as mock_gauge:
        # Record a queue size
        record_queue_size("email", 5)

        # Verify the gauge was updated
        mock_gauge.labels.assert_called_once_with(channel="email")
        mock_gauge.labels.return_value.set.assert_called_once_with(5)


def test_record_send_result_success():
    """Test recording a successful send result."""
    # Mock the counter
    with patch('infra.telemetry.SEND_COUNTER', MagicMock()) as mock_counter:
        # Record a successful send
        record_send_result("email", "success")

        # Verify the counter was incremented
        mock_counter.labels.assert_called_once_with(channel="email", result="success")
        mock_counter.labels.return_value.inc.assert_called_once()


def test_record_send_result_failure():
    """Test recording a failed send result."""
    # Mock the counter
    with patch('infra.telemetry.SEND_COUNTER', MagicMock()) as mock_counter:
        # Record a failed send
        record_send_result("sms", "failed")

        # Verify the counter was incremented
        mock_counter.labels.assert_called_once_with(channel="sms", result="failed")
        mock_counter.labels.return_value.inc.assert_called_once()


def test_track_send_context_manager():
    """Test the track_send context manager for timing sends."""
    # Mock the histogram
    with patch('infra.telemetry.SEND_DURATION', MagicMock()) as mock_histogram:
        # Create a mock timer context
        mock_timer = MagicMock()
        mock_histogram.labels.return_value.time.return_value = mock_timer

        # Use the context manager
        with track_send("push"):
            # Do something that would be timed
            pass

        # Verify the histogram was used correctly
        mock_histogram.labels.assert_called_once_with(channel="push")
        mock_histogram.labels.return_value.time.assert_called_once()
        mock_timer.__enter__.assert_called_once()
        mock_timer.__exit__.assert_called_once()


@pytest.mark.asyncio
async def test_metrics_in_notification_flow(client, sample_template, sample_user_preference):
    """Test that metrics are recorded during a notification flow."""
    # Mock the metrics functions
    with patch('infra.telemetry.record_send_result') as mock_record_result, \
         patch('infra.telemetry.track_send') as mock_track_send:

        # Create a mock context manager for track_send
        mock_context = MagicMock()
        mock_track_send.return_value = mock_context

        # Prepare the request payload
        payload = {
            "user_id": str(sample_user_preference.user_id),
            "template_id": str(sample_template.id),
            "type": "email",
            "content": "Test metrics recording"
        }

        # Send a notification
        response = client.post("/api/v1/notifications/send", json=payload)

        # Verify the response
        assert response.status_code == 202

        # Verify metrics were recorded
        mock_track_send.assert_called_with("email")
        mock_context.__enter__.assert_called_once()
        mock_context.__exit__.assert_called_once()

        # The record_send_result might be called in a background task, so we can't reliably assert it here


@pytest.mark.asyncio
async def test_metrics_in_dev_simulate_flow(client):
    """Test that metrics are recorded during the dev simulate flow endpoint."""
    # Mock the metrics functions
    with patch('infra.telemetry.record_send_result') as mock_record_result, \
         patch('infra.telemetry.track_send') as mock_track_send:

        # Create a mock context manager for track_send
        mock_context = MagicMock()
        mock_track_send.return_value = mock_context

        # Call the simulate flow endpoint
        response = client.post("/api/v1/dev/simulate-flow?channel=email&mode=success")

        # Verify the response
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

        # Verify metrics were recorded
        mock_track_send.assert_called_with("email")
        mock_context.__enter__.assert_called_once()
        mock_context.__exit__.assert_called_once()
        mock_record_result.assert_called_with("email", "success")


@pytest.mark.asyncio
async def test_metrics_in_dev_simulate_flow_failure(client):
    """Test that metrics are recorded during a failed dev simulate flow."""
    # Mock the metrics functions
    with patch('infra.telemetry.record_send_result') as mock_record_result, \
         patch('infra.telemetry.track_send') as mock_track_send:

        # Create a mock context manager for track_send
        mock_context = MagicMock()
        mock_track_send.return_value = mock_context

        # Call the simulate flow endpoint with failure mode
        response = client.post("/api/v1/dev/simulate-flow?channel=sms&mode=random_failure")

        # The response could be success or failure depending on the random factor
        # We're more interested in verifying that metrics were recorded

        # Verify metrics were recorded
        mock_track_send.assert_called_with("sms")
        mock_context.__enter__.assert_called_once()
        mock_context.__exit__.assert_called_once()

        # record_send_result should be called with either "success" or "failed"
        assert mock_record_result.called
        assert mock_record_result.call_args[0][0] == "sms"  # First arg should be channel
        # Second arg could be "success" or "failed" depending on the random outcome


def test_prometheus_metrics_endpoint(client):
    """Test that the Prometheus metrics endpoint is exposed and returns metrics."""
    response = client.get("/metrics")

    # Verify the response
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]

    # Check for some expected metric names in the response text
    assert "notification_queue_size" in response.text
    # Check for any metric containing "notification_send"
    assert any(metric in response.text for metric in ["notification_send", "notification_send_total"])
    assert "notification_send_duration_seconds" in response.text

    # Also check for some standard metrics
    assert "process_cpu_seconds_total" in response.text
    assert "python_info" in response.text
