# Lab: Backend Traces - Manual Instrumentation

### 🎯 Lab Goal

Add custom spans for item business operations so a create request shows more than the automatic HTTP span.

### 📝 What You'll Learn

Auto-instrumentation already traces the FastAPI request, ASGI receive/send events, and outbound `requests` calls. Manual spans capture business work that those libraries cannot see: creating an item, saving it, calling downstream APIs, and rejecting an invalid payload.

Complete the auto-traces lab first. Manual spans use the `TracerProvider` created in `src/instrumentation.py`. If that pipeline is missing, custom spans are not exported.

This backend stores items in memory. It does not use Redis, so Redis child spans are not expected here.

```
POST /api/items
        │
        ▼
manual business spans in routes.py / main.py
        │
        ▼
otel-collector:4318/v1/traces
        │
        ▼
Tempo / Grafana
```

### 📁 Files involved in this lab

| File | Role in this lab | Do you edit it? |
|---|---|---|
| `app-versions/backend/src/routes.py` | Add manual spans around item creation, saving, and downstream API calls. | Yes |
| `app-versions/backend/src/main.py` | Add a validation span in the existing `422` handler. FastAPI rejects an empty name before `routes.py` runs. | Yes |
| `app-versions/backend/src/instrumentation.py` | Already built in the auto-traces lab. It owns the `TracerProvider` and exports spans to the Collector. | No |
| `app-versions/backend/src/metrics.py` | Custom metrics from the previous lab. Leave it unchanged. | No |
| `app-versions/backend/requirements.txt` | Already contains the OpenTelemetry packages. No new package is required. | No |
| `app-versions/backend/Dockerfile.dev` | Development image. `src/` is mounted, so Python edits reload. | No |
| `compose/compose.dev.yaml` | Runs the backend on port `8000`. | No |
| `compose/grafana-datasources.yaml` | Registers Tempo in Grafana. | No |

### 📋 Tasks

**1. Update `src/routes.py`**

`src/routes.py` already has a tracer and a small `save_item` span. Extend the create flow with business spans and attributes.

Keep the existing imports, then use this tracer:

```python
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

tracer = trace.get_tracer("loving-translation-backend", "1.0.0")
```

Replace `save_item`, `call_other_apis`, and `create_item` with:

```python
def save_item(name: str, description: str) -> dict[str, str | int]:
    """Internal helper. The manual span makes this call visible in Tempo."""
    global _next_id
    with tracer.start_as_current_span("save_item") as span:
        span.set_attribute("item.name", name)
        span.set_attribute("item.description_length", len(description))
        with _lock:
            item = {
                "id": _next_id,
                "name": name,
                "description": description,
            }
            _items[_next_id] = item
            _next_id += 1
        span.set_attribute("item.id", item["id"])
        span.set_status(Status(StatusCode.OK))
        return item


def call_other_apis() -> None:
    """Call one in-stack API and one external API with requests."""
    with tracer.start_as_current_span("call_other_apis") as span:
        for url in (
            "http://frontend:3000/health",
            "https://httpbin.org/get",
        ):
            try:
                response = requests.get(url, timeout=5)
                span.set_attribute(f"downstream.{url}.status_code", response.status_code)
            except requests.RequestException as exc:
                # Keep the item API working if a downstream call fails.
                span.record_exception(exc)
                span.set_status(Status(StatusCode.ERROR, str(exc)))
        if span.status.status_code != StatusCode.ERROR:
            span.set_status(Status(StatusCode.OK))


@router.post("", response_model=Item, status_code=201)
def create_item(payload: ItemCreate) -> dict[str, str | int]:
    start = time.perf_counter()
    with tracer.start_as_current_span("create_item") as span:
        span.set_attribute("item.name", payload.name)
        span.set_attribute("item.name_length", len(payload.name))
        span.set_attribute("item.has_description", bool(payload.description))

        with tracer.start_as_current_span("validate_item") as validation_span:
            cleaned_name = payload.name.strip()
            validation_span.set_attribute("item.name_length", len(cleaned_name))
            if not cleaned_name:
                validation_span.set_status(Status(StatusCode.ERROR, "Empty name"))
                raise HTTPException(status_code=400, detail="Name required")
            validation_span.set_status(Status(StatusCode.OK))

        item = save_item(cleaned_name, payload.description)
        call_other_apis()
        span.set_attribute("item.id", item["id"])
        span.set_status(Status(StatusCode.OK))

    # A create is both an item operation and a write.
    item_requests_counter.add(1, {"operation": "create", "status": "success"})
    item_writes_counter.add(1, {"operation": "create"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "create"},
    )
    return item
```

**What this step does**

Auto-instrumentation already creates `POST /api/items`. These manual spans explain the business steps inside that request.

**What each part does**

- `trace.get_tracer("loving-translation-backend", "1.0.0")`  
  Gets a tracer. The Tempo service name still comes from `service.name` in `instrumentation.py`.

- `start_as_current_span("create_item")`  
  Creates the parent business span. Child spans created inside this `with` block become children of `create_item`. The context manager ends the span automatically.

- `span.set_attribute(...)`  
  Adds business facts that HTTP auto-spans do not know, such as item name length and item id.

- `validate_item`  
  A nested manual span for the business validation step.

- `save_item`  
  Records the in-memory write. Without this span, Tempo would not show the internal helper call.

- `call_other_apis`  
  Groups the two outbound HTTP calls. `RequestsInstrumentor` still creates the automatic `GET` child spans under this span.

- `span.set_status(Status(StatusCode.OK))`  
  Marks the business step as successful.

- `span.record_exception(exc)` and `StatusCode.ERROR`  
  Use both when a downstream call fails. `record_exception` stores the error details. `set_status(ERROR)` marks the span as failed in Tempo.

Leave list, get, update, and delete unchanged in this lab.

**2. Update `src/main.py`**

An empty name never reaches `create_item()`. FastAPI returns `422` first. Add a validation span in the existing handler:

```python
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

tracer = trace.get_tracer("loving-translation-backend", "1.0.0")
```

```python
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Count invalid payloads, then return FastAPI's normal 422 response.

    This lives in main.py because FastAPI rejects bad bodies before routes.py runs.
    Example: POST /api/items with {"name": ""} never reaches create_item().
    """
    with tracer.start_as_current_span("validate_request") as span:
        span.set_attribute("error.type", "invalid_payload")
        span.set_status(Status(StatusCode.ERROR, "Request validation failed"))
        validation_errors_counter.add(1, {"error_type": "invalid_payload"})
        return await request_validation_exception_handler(request, exc)
```

**What this file does after the change**

The metrics pipeline, routes, and `/health` stay the same. The new span makes a validation failure visible as its own business step under the automatic HTTP span.

**3. Deploy**

`src/` is mounted, so the backend reloads after these Python edits. Restart only if reload does not pick them up:

```bash
cd compose/
docker compose -f compose.dev.yaml up --build
```

**What this step does**

This lab changes Python only. No new package is added. The frontend must be running if you want the `frontend:3000/health` call to succeed. From your browser that frontend is on port `3001`. Inside Docker it is still port `3000`.

**4. Generate Traffic**

```bash
# Successful request
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'

# Validation error: empty name never reaches create_item()
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "", "description": "course notes"}'
```

**What this step does**

- The successful create should produce `create_item`, `validate_item`, `save_item`, and `call_other_apis`.
- The empty name should produce `validate_request` and HTTP status `422`.

Wait a few seconds for the spans to reach Tempo.

**5. Verify in Grafana Tempo**

Open Grafana (http://localhost:3000) → Explore → Tempo

Search for `loving-translation-backend`.

Expected hierarchy for a successful create:

```
POST /api/items (auto)
  ├─ POST /api/items http receive (auto)
  ├─ create_item (manual)
  │    ├─ validate_item (manual)
  │    ├─ save_item (manual)
  │    └─ call_other_apis (manual)
  │         ├─ GET (auto) - frontend /health
  │         └─ GET (auto) - httpbin.org
  └─ POST /api/items http send (auto)
```

Expected hierarchy for the empty-name request:

```
POST /api/items (auto)
  └─ validate_request (manual)
```

**What this hierarchy means**

- `(auto)` spans come from FastAPI or `requests` instrumentation.
- `(manual)` spans come from the code you added in this lab.
- Redis spans are not expected. This backend does not talk to Redis.

**6. Examine Custom Attributes**

Click on `create_item`:

- `item.name`
- `item.name_length`
- `item.has_description`
- `item.id`

Click on `save_item`:

- `item.name`
- `item.description_length`
- `item.id`

Click on `validate_request`:

- `error.type`: `invalid_payload`

If the manual spans are missing:

1. Confirm the auto-traces lab already created the `TracerProvider`.
2. Confirm `create_item()` uses `start_as_current_span`.
3. Send traffic again and wait a few seconds.
4. Search Tempo for `loving-translation-backend`.

### 🤖 AI Checkpoint

**Prompt:** "When should you create a custom span vs relying on auto-instrumentation? What makes a good span boundary?"

**Evaluate the response:** Should explain that auto-instrumentation covers HTTP requests and outbound HTTP calls, while custom spans are for business operations such as validating, saving, and calling downstream APIs. A good span is a meaningful unit of work with a clear start and end, not every function call and not the entire service.

### 📚 Resources

- [OpenTelemetry Python traces](https://opentelemetry.io/docs/languages/python/instrumentation/#traces)
- [Span concepts](https://opentelemetry.io/docs/concepts/signals/traces/#span)
