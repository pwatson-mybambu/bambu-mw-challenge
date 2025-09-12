from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from typing import Iterator

from prometheus_client import Counter, Gauge, Histogram, make_asgi_app

NOTIFICATION_SEND_TOTAL = Counter(
    "notification_send_total",
    "Total notifications attempted, labeled by channel and result.",
    labelnames=("channel", "result"),
)

NOTIFICATION_SEND_DURATION = Histogram(
    "notification_send_duration_seconds",
    "Duration of sending notifications, labeled by channel.",
    labelnames=("channel",),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10),
)

NOTIFICATION_QUEUE_SIZE = Gauge(
    "notification_queue_size",
    "Current size of a notification queue",
    labelnames=("queue",),
)

NOTIFICATION_ERRORS_TOTAL = Counter(
    "notification_errors_total",
    "Total errors encountered while sending notifications, labeled by type and error.",
    labelnames=("type", "error"),
)

QUEUE_SIZE = NOTIFICATION_QUEUE_SIZE
SEND_COUNTER = NOTIFICATION_SEND_TOTAL
SEND_DURATION = NOTIFICATION_SEND_DURATION


def mount_prometheus(app):
    app.mount("/metrics", make_asgi_app())


def record_queue_size(channel: str, size: int):
    try:
        QUEUE_SIZE.labels(channel=channel).set(size)
    except Exception:
        pass


@contextmanager
def track_send(channel: str) -> Iterator[None]:
    timer = SEND_DURATION.labels(channel=channel).time()
    try:
        with timer:
            yield
    except Exception as exc:
        try:
            NOTIFICATION_ERRORS_TOTAL.labels(type=channel, error=exc.__class__.__name__).inc()
        finally:
            raise


def record_send_result(channel: str, result: str):
    try:
        SEND_COUNTER.labels(channel=channel, result=result).inc()
    except Exception:
        pass


def setup_tracing(app):
    # Skip instrumentation in pytest runs to avoid noisy warnings
    if os.getenv("PYTEST_CURRENT_TEST"):
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            SimpleSpanProcessor,
            ConsoleSpanExporter,
        )
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        service_name = os.getenv("OTEL_SERVICE_NAME", "notification-service")
        endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        traces_exporter = os.getenv("OTEL_TRACES_EXPORTER", "").strip().lower()

        # Guard: don't override if a provider is already set
        current = trace.get_tracer_provider()
        if current and current.__class__.__name__ != "ProxyTracerProvider":
            return

        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)

        if traces_exporter == "console":
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        elif endpoint:
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces")))

        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)

    except Exception as exc:
        logging.getLogger(__name__).debug("OpenTelemetry setup skipped: %s", exc)
