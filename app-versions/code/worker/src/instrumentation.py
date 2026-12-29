"""OpenTelemetry metrics setup for the translation worker.

This file builds the MeterProvider pipeline and starts auto-instrumentation.
The worker does not talk to Prometheus. It sends metrics to the OpenTelemetry
Collector, and Prometheus scrapes the Collector.
"""

import logging
import os

from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

logger = logging.getLogger(__name__)


def setup_instrumentation() -> None:
    """Configure the OpenTelemetry metrics pipeline."""
    # service.name becomes exported_job="translation-worker" in Prometheus.
    resource = Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", "translation-worker")}
    )

    # Use the Docker service name otel-collector, not localhost.
    # Inside the worker container, localhost is the worker itself.
    otlp_endpoint = os.getenv(
        "OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4318"
    )

    # Collect metrics in memory and push them to the Collector on an interval.
    # The lab default is 60 seconds, so new values can take up to a minute.
    metric_reader = PeriodicExportingMetricReader(
        exporter=OTLPMetricExporter(
            endpoint=f"{otlp_endpoint}/v1/metrics",
        ),
        export_interval_millis=int(
            os.getenv("OTEL_METRIC_EXPORT_INTERVAL_MS", "60000")
        ),
    )

    meter_provider = MeterProvider(
        resource=resource,
        metric_readers=[metric_reader],
    )
    # Must run before any instrumentor records a value. If this is later,
    # metrics write to a no-op provider and are dropped.
    metrics.set_meter_provider(meter_provider)

    # Patch redis-py so each Redis command can create a span.
    # The Python Redis instrumentor produces traces only, not metrics.
    # Business metrics such as job throughput are added in a later lab.
    RedisInstrumentor().instrument()

    # Auto-collect process and system metrics: CPU, memory, network I/O, GC.
    SystemMetricsInstrumentor().instrument()

    logger.info("OpenTelemetry instrumentation initialised")
