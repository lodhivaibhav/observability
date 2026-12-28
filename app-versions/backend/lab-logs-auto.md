# Lab: Backend Logs - Auto-Instrumentation

### 🎯 Lab Goal

Enable automatic trace context correlation in FastAPI backend logs using Python `logging` and OpenTelemetry.

### 📝 What You'll Learn

Python `logging` + OpenTelemetry automatically attaches `trace_id` and `span_id` to logs written inside a traced request. That lets you connect a log in Loki with its trace in Tempo.

This is the Python version of the frontend logs lab. Python's built-in `logging` module takes the place of Winston, and `LoggingInstrumentor` takes the place of `WinstonInstrumentation`.

Complete the metrics and traces labs first. This lab adds a logs pipeline beside them. The trace pipeline is required, because the IDs come from the active span.

```
curl / FastAPI request
        │
        ▼
FastAPIInstrumentor starts the HTTP span
        │
        ▼
logger.info(...) in routes.py or main.py
        │
        ├──────────────► console (JSON)
        ▼
LoggingInstrumentor forwards the log with trace_id and span_id
        │
        ▼
backend container  --OTLP HTTP-->  otel-collector:4318/v1/logs
                                          │
                                          ▼
                                         Loki
                                          │
                                          ▼
                                   Grafana Explore
```

### 📁 Files involved in this lab

| File | Role in this lab | Do you edit it? |
|---|---|---|
| `app-versions/backend/requirements.txt` | Add `opentelemetry-instrumentation-logging`. | Yes |
| `app-versions/backend/src/logger.py` | New shared logger with JSON console output. | Yes |
| `app-versions/backend/src/instrumentation.py` | Add the logs pipeline: `LoggerProvider`, log processor, OTLP log exporter, and `LoggingInstrumentor`. Keep the existing metrics and traces setup. | Yes |
| `app-versions/backend/src/routes.py` | Write logs for item creation and downstream failures. | Yes |
| `app-versions/backend/src/main.py` | Write a startup log and a validation warning. | Yes |
| `app-versions/backend/src/metrics.py` | Custom business metrics. Leave it unchanged. | No |
| `compose/compose.dev.yaml` | Runs the backend on port `8000` with `LOG_LEVEL=debug`. | No |
| `compose/otel-collector-config.yaml` | Receives OTLP logs on port `4318` and exports them to Loki. | No |
| `compose/loki-config.yaml` | Loki stores the logs. | No |
| `compose/grafana-datasources.yaml` | Registers Loki in Grafana. | No |

### 📋 Tasks

**1. Install the logging instrumentation**

Add this line to `app-versions/backend/requirements.txt`:

```text
opentelemetry-instrumentation-logging==0.61b0
```

**Package Purposes:**

- `logging`: Python's built-in logging library. Nothing to install.
- `opentelemetry-instrumentation-logging`: Connects Python `logging` to OpenTelemetry and forwards log records through the SDK pipeline.
- `opentelemetry-sdk`: Already installed. Provides `LoggerProvider` and `BatchLogRecordProcessor`.
- `opentelemetry-exporter-otlp-proto-http`: Already installed. Provides `OTLPLogExporter`, which sends logs to the Collector over OTLP HTTP.

**2. Create `src/logger.py`**

```python
"""Shared logger for the FastAPI backend."""

import json
import logging
import os
import sys
from datetime import datetime, timezone

from opentelemetry import trace

# Attributes every LogRecord already has. Anything else came from extra={...}.
_RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    """Write each console log as one JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "message": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED:
                entry[key] = value

        # Console copy of the trace context. Loki gets these IDs from OpenTelemetry.
        span_context = trace.get_current_span().get_span_context()
        if span_context.is_valid:
            entry["trace_id"] = format(span_context.trace_id, "032x")
            entry["span_id"] = format(span_context.span_id, "016x")

        if record.exc_info:
            entry["stack"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def setup_logging() -> None:
    """Set the root log level and add the JSON console handler."""
    root = logging.getLogger()
    root.setLevel(os.getenv("LOG_LEVEL", "info").upper())
    # The OTLP exporters use urllib3. Keep its debug output out of the log pipeline.
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(JsonFormatter())
    root.addHandler(console)


logger = logging.getLogger("loving-translation-backend")
```

**What this step does**

- `setup_logging()` configures the root logger. Python's root logger defaults to `WARNING`, so `logger.info()` calls are dropped until the level is set.
- `JsonFormatter` prints one JSON object per log line, including any `extra` fields.
- `logger` is the shared logger that `routes.py` and `main.py` import.

**3. Update `src/instrumentation.py`**

Add these imports:

```python
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

from src.logger import setup_logging
```

Then add the logs pipeline at the end of `setup_instrumentation()`. The full file looks like this:

```python
"""OpenTelemetry metrics, traces, and logs pipeline for the FastAPI backend."""

from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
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
    resource = Resource.create({"service.name": "loving-translation-backend"})

    # --- Metrics pipeline (unchanged) ---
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
    metrics.set_meter_provider(meter_provider)
    SystemMetricsInstrumentor().instrument()

    # --- Traces pipeline (unchanged) ---
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(
                endpoint="http://otel-collector:4318/v1/traces",
            )
        )
    )
    trace.set_tracer_provider(tracer_provider)
    RequestsInstrumentor().instrument()

    # --- Logs pipeline (new) ---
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

    # Must run after set_logger_provider().
    LoggingInstrumentor().instrument()


def instrument_app(app: FastAPI) -> None:
    """Attach FastAPI auto-instrumentation after the app is created."""
    FastAPIInstrumentor.instrument_app(app)
```

**What each new part does**

- `LoggerProvider(resource=resource)`  
  The logs pipeline. It reuses `service.name`, which becomes `service_name` in Loki.

- `OTLPLogExporter(endpoint="http://otel-collector:4318/v1/logs")`  
  Sends logs to the Collector. Use `/v1/logs` and the Docker name `otel-collector`.

- `BatchLogRecordProcessor(...)`  
  Collects logs and exports them in batches.

- `set_logger_provider(logger_provider)`  
  Makes this the global logs provider.

- `LoggingInstrumentor().instrument()`  
  Adds an OpenTelemetry handler to Python's root logger. Every log that reaches the root logger is exported, and the active span's `trace_id` and `span_id` are attached automatically.

**4. Add `logger` calls**

The backend has no existing `print()` calls, so add new log lines instead.

Import the logger at the top of `src/routes.py`:

```python
from src.logger import logger
```

**In `src/routes.py` — item created:**

Add this inside the `create_item` span, after `span.set_attribute("item.id", item["id"])`:

```python
        logger.info(
            "Item created",
            extra={"item_id": item["id"], "item_name": cleaned_name},
        )
```

**In `src/routes.py` — downstream error:**

Add this inside the `except requests.RequestException as exc:` block of `call_other_apis()`:

```python
                logger.exception("Downstream call failed", extra={"url": url})
```

**In `src/routes.py` — validation failure:**

Add this inside the `if not cleaned_name:` block, before the `raise`:

```python
                logger.warning(
                    "Validation failed: empty name",
                    extra={"reason": "empty_name"},
                )
```

**In `src/main.py` — startup and validation logs:**

Import the logger after `setup_instrumentation()`, next to the other `src` imports:

```python
from src.logger import logger
```

Add this inside the `validate_request` span:

```python
        logger.warning(
            "Request validation failed",
            extra={"reason": "invalid_payload", "error_count": len(exc.errors())},
        )
```

Add this at the end of the file, after `instrument_app(app)`:

```python
logger.info("Backend started", extra={"port": 8000})
```

**What this step does**

- `extra` fields become log attributes in Loki.
- `logger.exception()` logs at `ERROR` and includes the traceback.
- Do not use reserved `LogRecord` names such as `name`, `message`, or `module` as `extra` keys. Python raises a `KeyError` for those.
- The startup log is written outside any span, so it has no `trace_id`.

**5. Deploy**

```bash
cd compose/
docker compose -f compose.dev.yaml up --build backend
```

A rebuild is required because `requirements.txt` changed.

**6. Generate Traffic**

```bash
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'

# Validation warning
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": ""}'
```

Wait about 10–15 seconds. Both the SDK and the Collector batch logs before sending them.

**7. Verify in Grafana Loki**

Open Grafana (http://localhost:3000) → Explore → Loki

Query:

```logql
{service_name="loving-translation-backend"}
```

Expand an `Item created` log. Find the `trace_id` and `span_id` fields. You can search for that `trace_id` in Tempo to see the matching trace.

To show only the logs for one trace:

```logql
{service_name="loving-translation-backend"} | trace_id="<trace-id>"
```

Loki stores `trace_id`, `span_id`, and the `extra` fields as structured metadata, so this query does not need `| json`.

If no backend logs appear:

1. Confirm `setup_logging()` sets the root log level.
2. Confirm `set_logger_provider(logger_provider)` runs before `LoggingInstrumentor().instrument()`.
3. Confirm the exporter endpoint is `http://otel-collector:4318/v1/logs`.
4. Send traffic again and wait a few seconds.

Uvicorn's own access logs stay in the console. Uvicorn configures those loggers separately, and they do not pass through the root logger.

### 🤖 AI Checkpoint

**Prompt:** "How does OpenTelemetry's Python logging instrumentation automatically add trace context to logs without manual code changes?"

**Evaluate the response:** Should explain that `LoggingInstrumentor` attaches an OpenTelemetry handler to Python's root logger, that the handler reads the currently active span from OpenTelemetry's context, and that it attaches that span's `trace_id` and `span_id` to the exported log record.

### 📚 Resources

- [OpenTelemetry Python logs](https://opentelemetry.io/docs/languages/python/instrumentation/#logs)
- [Python Logging Instrumentation](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/logging/logging.html)
- [Python logging module](https://docs.python.org/3/library/logging.html)
