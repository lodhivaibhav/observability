"""Custom business metrics for the FastAPI items backend.

This file only creates the instruments. It does not record values by itself.
`routes.py` records item operations. `main.py` records validation failures.

These meters use the global MeterProvider created in `instrumentation.py`.
Import this module only after `setup_instrumentation()` has run.
"""

from opentelemetry import metrics

# Meter name/version identify this instrumentation library.
# The Prometheus service name still comes from service.name in instrumentation.py.
meter = metrics.get_meter("loving-translation-backend", "1.0.0")

# Counter: total item operations, including reads and missing items.
# Labels used later: operation=list|create|get|update|delete, status=success|not_found
item_requests_counter = meter.create_counter(
    "items.requests.total",
    description="Total item API operations",
    unit="1",
)

# Counter: only storage changes. Reads are not counted here.
# Label used later: operation=create|update|delete
item_writes_counter = meter.create_counter(
    "items.writes.total",
    description="Total item create, update, and delete operations",
    unit="1",
)

# Histogram: how long the item handler took, in milliseconds.
# Prometheus will expose this as items_request_duration_milliseconds_* .
item_request_duration = meter.create_histogram(
    "items.request.duration",
    description="Item operation processing time",
    unit="ms",
)

# Counter: requests rejected by FastAPI validation before a route runs.
# Example: POST /api/items with an empty name.
validation_errors_counter = meter.create_counter(
    "items.validation.errors.total",
    description="Item request validation errors",
    unit="1",
)
