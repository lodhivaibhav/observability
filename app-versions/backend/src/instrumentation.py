"""OpenTelemetry metrics pipeline for the FastAPI backend.

This file does not define item metrics. It creates the MeterProvider that both
auto-instrumentation and `metrics.py` write to, then exports those metrics to
the OpenTelemetry Collector. Prometheus scrapes the Collector, not this app.
"""

from fastapi import FastAPI
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource


def setup_instrumentation() -> None:
    """Configure the metrics pipeline and start process metrics."""
    # service.name becomes exported_job in Prometheus.
    resource = Resource.create({"service.name": "loving-translation-backend"})

    # Send metrics to the Collector container every 10 seconds.
    # Use the Docker service name otel-collector, not localhost.
    metric_reader = PeriodicExportingMetricReader(
        exporter=OTLPMetricExporter(
            endpoint="http://otel-collector:4318/v1/metrics",
        ),
        export_interval_millis=10000,
    )

    meter_provider = MeterProvider(
        resource=resource,
        metric_readers=[metric_reader],
    )
    # Must run before any meter or instrumentor records a value.
    metrics.set_meter_provider(meter_provider)

    # Auto-collect process and system metrics: CPU, memory, GC.
    SystemMetricsInstrumentor().instrument()


def instrument_app(app: FastAPI) -> None:
    """Attach FastAPI auto-instrumentation after the app is created."""
    # Records HTTP metrics such as request duration, status code, and route.
    FastAPIInstrumentor.instrument_app(app)