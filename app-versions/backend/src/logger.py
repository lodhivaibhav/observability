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
