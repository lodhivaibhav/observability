"""OpenTelemetry metrics, logs, and traces setup for the translation worker.

The worker does not talk to Prometheus, Loki, or Tempo directly. It sends
metrics, logs, and traces to the OpenTelemetry Collector. Prometheus scrapes
the Collector, logs go to Loki, and traces go to Tempo.
"""

import logging
import os

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

logger = logging.getLogger(__name__)


def setup_instrumentation() -> None:
    """Configure the OpenTelemetry metrics, logs, and traces pipelines."""
    # service.name becomes exported_job in Prometheus, service_name in Loki,
    # and the service name in Tempo.
    resource = Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", "translation-worker")}
    )

    # Use the Docker service name otel-collector, not localhost.
    # Inside the worker container, localhost is the worker itself.
    otlp_endpoint = os.getenv(
        "OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4318"
    )

    # --- Metrics pipeline ---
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

    # --- Logs pipeline ---
    # The OTLP exporters use urllib3. Keep its debug output out of the log pipeline.
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(
            # Use /v1/logs. Batching means a log can take a few seconds to appear.
            OTLPLogExporter(endpoint=f"{otlp_endpoint}/v1/logs")
        )
    )
    # Must run before LoggingInstrumentor so exported logs use this provider.
    set_logger_provider(logger_provider)

    # Attach an OpenTelemetry handler to Python's root logger.
    # Existing logger.info() and logger.error() calls are then exported to Loki.
    # The lab shows sdk LoggingHandler, which is deprecated in this SDK version.
    # LoggingInstrumentor installs the supported handler. After the TracerProvider
    # is set, logs written inside a span also get that span's trace_id and span_id.
    LoggingInstrumentor().instrument()

    # --- Traces pipeline ---
    # TracerProvider is the traces pipeline. Without it, RedisInstrumentor has
    # nowhere to export Redis spans.
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            # Use /v1/traces. Batching means a span can take a few seconds to appear.
            OTLPSpanExporter(endpoint=f"{otlp_endpoint}/v1/traces")
        )
    )
    # Must run before RedisInstrumentor().instrument().
    trace.set_tracer_provider(tracer_provider)

    # Patch redis-py so each Redis command creates a span, such as BRPOP and PUBLISH.
    # These spans are isolated until the next lab adds context propagation.
    # The Python Redis instrumentor produces traces only, not metrics.
    RedisInstrumentor().instrument()

    # Auto-collect process and system metrics: CPU, memory, network I/O, GC.
    SystemMetricsInstrumentor().instrument()

    logger.info("OpenTelemetry instrumentation initialised")
