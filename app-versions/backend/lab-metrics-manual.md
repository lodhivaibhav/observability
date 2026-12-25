# Lab: Backend Metrics - Manual Instrumentation

### 🎯 Lab Goal

Add custom business metrics for item operations that auto-instrumentation does not capture.

### 📝 What You'll Learn

Auto-instrumentation already records HTTP facts: method, status code, route, and request duration. Manual metrics record business facts: items created, items updated or deleted, how long the item logic took, and validation failures.

Complete the auto-instrumentation lab first. Manual metrics use the `MeterProvider` created in `src/instrumentation.py`. If that pipeline is missing, these counters have nowhere to send data.

The backend still does **not** talk to Prometheus. Manual metrics use the same path as auto metrics:

```
routes.py records a business metric
        │
        ▼
MeterProvider in instrumentation.py
        │
        ▼
otel-collector:4318/v1/metrics
        │
        ▼
Prometheus scrapes the Collector
```

### 📁 Files involved in this lab

| File | Role in this lab | Do you edit it? |
|---|---|---|
| `app-versions/backend/src/metrics.py` | New file. Creates the custom counters and histogram. | Yes, create it |
| `app-versions/backend/src/routes.py` | Item APIs. Add metric calls around create, read, update, delete, and missing items. | Yes |
| `app-versions/backend/src/main.py` | Starts the metrics pipeline first, then registers routes. Add a validation-error handler here, because FastAPI rejects bad payloads before `routes.py` runs. | Yes |
| `app-versions/backend/src/instrumentation.py` | Already built in the auto lab. It owns the `MeterProvider` and exports metrics to the Collector. | No |
| `app-versions/backend/requirements.txt` | Already contains the OpenTelemetry packages from the auto lab. No new package is required. | No |
| `app-versions/backend/Dockerfile.dev` | Development image. `src/` is mounted, so code edits reload without a rebuild. | No |
| `compose/compose.dev.yaml` | Runs the backend on port `8000` and mounts `src/`. | No |
| `compose/prometheus.yaml` | Scrapes the Collector. It does not scrape the backend. | No |

### 📋 Tasks

**1. Create `src/metrics.py`**

Create `app-versions/backend/src/metrics.py`:

```python
"""Custom business metrics for the FastAPI items backend."""

from opentelemetry import metrics

meter = metrics.get_meter("translation-backend", "1.0.0")

item_requests_counter = meter.create_counter(
    "items.requests.total",
    description="Total item API operations",
    unit="1",
)

item_writes_counter = meter.create_counter(
    "items.writes.total",
    description="Total item create, update, and delete operations",
    unit="1",
)

item_request_duration = meter.create_histogram(
    "items.request.duration",
    description="Item operation processing time",
    unit="ms",
)

validation_errors_counter = meter.create_counter(
    "items.validation.errors.total",
    description="Item request validation errors",
    unit="1",
)
```

**What this file does**

This file only defines instruments. It does not record anything until `routes.py` or `main.py` calls `.add()` or `.record()`.

**What each instrument is for**

| Instrument | Type | What it answers |
|---|---|---|
| `item_requests_counter` | Counter | How many item operations succeeded? |
| `item_writes_counter` | Counter | How many creates, updates, and deletes happened? |
| `item_request_duration` | Histogram | How long did the item logic take? |
| `validation_errors_counter` | Counter | How many requests failed validation? |

A **Counter** only goes up. Use it for totals.  
A **Histogram** stores a distribution. Use it for latency, so Prometheus can calculate p95.

**What each line does**

- `metrics.get_meter("translation-backend", "1.0.0")`  
  Gets a meter from the global provider set in `instrumentation.py`. The meter name is not the Prometheus service name. The service name still comes from `service.name` in `instrumentation.py`.

- `create_counter(...)` / `create_histogram(...)`  
  Registers the metric names. OpenTelemetry uses dots: `items.requests.total`. Prometheus later shows underscores: `items_requests_total`.

- `unit="ms"`  
  Tells the exporter the histogram is in milliseconds. Prometheus then names the series `items_request_duration_milliseconds_*`.

**2. Instrument `src/routes.py`**

Add this import at the top of `app-versions/backend/src/routes.py`:

```python
import time

from src.metrics import (
    item_request_duration,
    item_requests_counter,
    item_writes_counter,
)
```

Then replace the five route functions with these instrumented versions. The item storage logic stays the same. Only the metric calls are new.

```python
@router.get("", response_model=list[Item])
def list_items() -> list[dict[str, str | int]]:
    start = time.perf_counter()
    with _lock:
        items = list(_items.values())
    item_requests_counter.add(1, {"operation": "list", "status": "success"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "list"},
    )
    return items


@router.post("", response_model=Item, status_code=201)
def create_item(payload: ItemCreate) -> dict[str, str | int]:
    global _next_id
    start = time.perf_counter()
    with _lock:
        item = {
            "id": _next_id,
            "name": payload.name,
            "description": payload.description,
        }
        _items[_next_id] = item
        _next_id += 1
    item_requests_counter.add(1, {"operation": "create", "status": "success"})
    item_writes_counter.add(1, {"operation": "create"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "create"},
    )
    return item


@router.get("/{item_id}", response_model=Item)
def get_item(item_id: Annotated[int, Path(ge=1)]) -> dict[str, str | int]:
    start = time.perf_counter()
    with _lock:
        item = _items.get(item_id)
    if item is None:
        item_requests_counter.add(1, {"operation": "get", "status": "not_found"})
        item_request_duration.record(
            (time.perf_counter() - start) * 1000,
            {"operation": "get"},
        )
        raise HTTPException(status_code=404, detail="Item not found")
    item_requests_counter.add(1, {"operation": "get", "status": "success"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "get"},
    )
    return item


@router.put("/{item_id}", response_model=Item)
def update_item(
    item_id: Annotated[int, Path(ge=1)],
    payload: ItemUpdate,
) -> dict[str, str | int]:
    start = time.perf_counter()
    with _lock:
        item = _items.get(item_id)
        if item is None:
            item_requests_counter.add(1, {"operation": "update", "status": "not_found"})
            item_request_duration.record(
                (time.perf_counter() - start) * 1000,
                {"operation": "update"},
            )
            raise HTTPException(status_code=404, detail="Item not found")
        if payload.name is not None:
            item["name"] = payload.name
        if payload.description is not None:
            item["description"] = payload.description
    item_requests_counter.add(1, {"operation": "update", "status": "success"})
    item_writes_counter.add(1, {"operation": "update"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "update"},
    )
    return item


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: Annotated[int, Path(ge=1)]) -> None:
    start = time.perf_counter()
    with _lock:
        if item_id not in _items:
            item_requests_counter.add(1, {"operation": "delete", "status": "not_found"})
            item_request_duration.record(
                (time.perf_counter() - start) * 1000,
                {"operation": "delete"},
            )
            raise HTTPException(status_code=404, detail="Item not found")
        del _items[item_id]
    item_requests_counter.add(1, {"operation": "delete", "status": "success"})
    item_writes_counter.add(1, {"operation": "delete"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "delete"},
    )
```

**What this file does after the change**

`routes.py` is where the business work happens, so this is where manual metrics belong.

- `time.perf_counter()` marks the start of the item operation.
- `item_requests_counter.add(...)` counts the outcome: `success` or `not_found`.
- `item_writes_counter.add(...)` counts only create, update, and delete.
- `item_request_duration.record(...)` stores how many milliseconds the handler took.
- Attributes such as `operation="create"` become Prometheus labels. You can then filter with `{operation="create"}`.

Do **not** put item `id` or item `name` on a metric. Those values keep growing and create too many Prometheus series. Keep labels small: `operation`, `status`, `error_type`.

**Why validation is not counted in `routes.py`**

`ItemCreate` already requires `name` with `min_length=1`. If a client sends `{"name": ""}`, FastAPI returns `422` **before** `create_item()` runs. A counter inside `create_item()` would never see that failure. That is why validation metrics belong in `main.py`.

**3. Update `src/main.py`**

`src/main.py` must start the metrics pipeline before route modules create meters. Import routes **after** `setup_instrumentation()`.

```python
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError

from src.instrumentation import instrument_app, setup_instrumentation

setup_instrumentation()

from src.metrics import validation_errors_counter
from src.routes import router

app = FastAPI(title="Translation Backend", version="1.0.0")
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    validation_errors_counter.add(1, {"error_type": "invalid_payload"})
    return await request_validation_exception_handler(request, exc)


instrument_app(app)
```

**What this file does after the change**

1. `setup_instrumentation()` creates the `MeterProvider` first.
2. `src.metrics` and `src.routes` are imported after that provider exists.
3. The item routes and `/health` stay the same.
4. `validation_exception_handler` runs when FastAPI rejects a bad body, such as an empty name or a missing field.
5. The handler increments `items.validation.errors.total`, then returns FastAPI's normal `422` response.
6. `instrument_app(app)` still records the automatic HTTP metrics from the previous lab.

Keep `instrument_app(app)` at the end. The new handler is part of the app, so it should be registered before FastAPI is wrapped.

**4. Deploy**

If the auto-instrumentation stack is already running, the mounted `src/` folder reloads the new Python files. Restart only if reload does not pick them up:

```bash
cd compose/
docker compose -f compose.dev.yaml up --build
```

**What this step does**

This lab adds Python files only. It does not add packages, so a rebuild is optional when the backend container is already running from the auto lab. `--build` is still safe if you are starting from a stopped stack.

The backend remains on the `app` network and still exports to `http://otel-collector:4318/v1/metrics`. Do not add a Prometheus scrape job for the backend.

**5. Generate Various Request Types**

```bash
# Successful create
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'

# Successful read and update
curl http://localhost:8000/api/items
curl http://localhost:8000/api/items/1

curl -X PUT http://localhost:8000/api/items/1 \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook-2"}'

# Missing item
curl http://localhost:8000/api/items/999

# Validation error: empty name never reaches create_item()
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "", "description": "course notes"}'
```

**What this step does**

- The create, list, get, and update calls increase `items_requests_total` and `items_writes_total`.
- `GET /api/items/999` records `status="not_found"`.
- The empty name records `items_validation_errors_total`. That request also appears in the automatic HTTP metric as status `422`.

Wait about 10 seconds for the next metrics export.

**6. Verify in Prometheus**

Open http://localhost:9090. Use the `service.name` from your `instrumentation.py`. If it is `loving-translation-backend`, query:

- `items_requests_total{exported_job="loving-translation-backend"}` — item operations by `operation` and `status`
- `rate(items_requests_total{exported_job="loving-translation-backend"}[5m])` — operation rate
- `items_writes_total{exported_job="loving-translation-backend",operation="create"}` — creates only
- `histogram_quantile(0.95, rate(items_request_duration_milliseconds_bucket{exported_job="loving-translation-backend"}[5m]))` — 95th percentile item-handler latency
- `items_validation_errors_total{exported_job="loving-translation-backend"}` — validation failures

**What these queries check**

- `items_requests_total` is the business request count. It is separate from `http_server_duration_milliseconds_count`.
- `items_writes_total` counts storage changes, not reads.
- The histogram query estimates latency for the item logic only.
- `items_validation_errors_total` should increase after the empty-name request.

If the new series are missing:

1. Confirm `setup_instrumentation()` runs before `src.routes` is imported.
2. Confirm `src/metrics.py` exists and `routes.py` calls `.add()` / `.record()`.
3. Send traffic again and wait 10 seconds.
4. Check `exported_job` matches `service.name` in `instrumentation.py`.

### 🤖 AI Checkpoint

**Prompt:** "What's the difference between auto-instrumented HTTP metrics (like `http_server_duration_milliseconds`) and manual business metrics (like `items_request_duration_milliseconds`)?"

**Evaluate the response:** Should explain that auto metrics track the HTTP layer for every request, including routing and middleware, while manual metrics track specific item logic such as creates, updates, deletes, missing items, and validation failures. Should also mention that both can exist for the same request and answer different questions.

### 📚 Resources

- [OpenTelemetry Python Metrics](https://opentelemetry.io/docs/languages/python/instrumentation/#metrics)
- [Metrics API instruments](https://opentelemetry.io/docs/concepts/signals/metrics/#metric-instruments)
- [Semantic Conventions for Metrics](https://opentelemetry.io/docs/specs/semconv/general/metrics/)
