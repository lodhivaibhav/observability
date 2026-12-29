"""OpenTelemetry metrics, traces, and logs pipeline for the FastAPI backend.

This file does not define item metrics or custom spans. It creates the
MeterProvider, TracerProvider, and LoggerProvider that auto-instrumentation,
`metrics.py`, and `logger.py` write to, then exports that telemetry to the
OpenTelemetry Collector. Prometheus scrapes the Collector. Grafana reads
traces from Tempo and logs from Loki.
"""

from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor
from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from src.logger import setup_logging


def setup_instrumentation() -> None:
    """Configure the metrics, traces, and logs pipelines."""
    # service.name becomes exported_job in Prometheus and the Tempo service name.
    resource = Resource.create({"service.name": "loving-translation-backend"})

    # --- Metrics pipeline ---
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

    # --- Traces pipeline ---
    # TracerProvider is the traces pipeline. Without it, FastAPIInstrumentor
    # has nowhere to export HTTP spans.
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            # Use /v1/traces, not /v1/metrics. Batching means a request can take
            # a few seconds to appear in Grafana Tempo.
            OTLPSpanExporter(
                endpoint="http://otel-collector:4318/v1/traces",
            )
        )
    )
    # Must run before requests are served. main.py calls this at startup,
    # then instrument_app(app) wraps FastAPI.
    trace.set_tracer_provider(tracer_provider)

    # Auto-trace outbound requests calls. Must run after the TracerProvider is set.
    RequestsInstrumentor().instrument()

    # ------------------------------------------------------------------
    # REDIS INSTRUMENTATION
    # Records Redis commands such as LPUSH as spans.
    # This does not send the trace to another-backend.
    # Redis messages have no headers, so jobs.py must copy the trace
    # into the job JSON. That manual step is separate from this line.
    # ------------------------------------------------------------------
    RedisInstrumentor().instrument()

    # --- Logs pipeline ---
    # Set the root log level and the JSON console handler.
    setup_logging()

    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(
            OTLPLogExporter(
                endpoint="http://otel-collector:4318/v1/logs",
            )
        )
    )
    set_logger_provider(logger_provider)

    # Forwards Python logs to the LoggerProvider and attaches the active
    # span's trace_id and span_id. Must run after set_logger_provider().
    LoggingInstrumentor().instrument()


def instrument_app(app: FastAPI) -> None:
    """Attach FastAPI auto-instrumentation after the app is created."""
    # Records HTTP metrics and, now that a TracerProvider exists, HTTP spans
    # such as POST /api/items plus ASGI receive/send child spans.
    FastAPIInstrumentor.instrument_app(app)
