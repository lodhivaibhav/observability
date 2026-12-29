"""OpenTelemetry traces and logs setup for another-backend.

======================================================================
REDIS SPANS ARE NOT CONTEXT PROPAGATION
======================================================================
This service reads jobs from Redis. Traces are exported to the Collector,
and Tempo stores them.

RedisInstrumentor only records the Redis command:
    BRPOP becomes its own span, with details such as the command name.

It does NOT continue the backend trace. Redis has no headers, so the
producer trace has to be restored manually in consumer.py by reading
_traceContext from the job.

Without that manual step, Tempo shows:
    backend enqueue_job          one trace
    another-backend process_job  a different trace
    BRPOP                        a separate trace, because it runs before
                                 the job's _traceContext can be read
======================================================================
"""

import os

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def setup_instrumentation() -> None:
    """Configure the traces and logs pipelines."""
    resource = Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", "another-backend")}
    )

    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint="http://otel-collector:4318/v1/traces")
        )
    )
    trace.set_tracer_provider(tracer_provider)

    # Records BRPOP as its own span. It runs before process_job starts,
    # so it stays in a separate trace.
    RedisInstrumentor().instrument()

    # --- Logs pipeline ---
    # Send logs in batches to the Collector, which forwards them to Loki.
    # Reusing resource makes them searchable as service_name="another-backend".
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(
            OTLPLogExporter(endpoint="http://otel-collector:4318/v1/logs")
        )
    )
    set_logger_provider(logger_provider)

    # Forward Python logs to the LoggerProvider. A log written inside
    # process_job gets that span's trace_id, which is the same trace_id
    # as the backend's "Job queued" log.
    LoggingInstrumentor().instrument()


def instrument_app(app: FastAPI) -> None:
    """Trace HTTP routes such as GET /health."""
    FastAPIInstrumentor.instrument_app(app)
