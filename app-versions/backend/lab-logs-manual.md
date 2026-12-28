# Lab: Backend Logs - Manual Instrumentation

### 🎯 Lab Goal

Add structured business logs with custom context for item operations in the FastAPI backend.

### 📝 What You'll Learn

Manual logging adds business context that complements auto-instrumented trace context: item IDs, operation names, validation errors, downstream results, and operational events.

This is the Python version of the frontend manual logs lab. The frontend passes context as a second object, `logger.info('message', { session_id })`. Python passes it through `extra`, `logger.info("message", extra={"item_id": item_id})`.

Complete [lab-logs-auto.md](lab-logs-auto.md) first. That lab builds the logs pipeline. This lab only adds log calls that use it, so no new packages are needed.

```
logger.info("Item created", extra={"item_id": 1})
        │
        ├─ You choose:      message, level, item_id
        └─ OpenTelemetry:   trace_id, span_id, service_name, timestamp
        │
        ▼
otel-collector ──► Loki ──► Grafana Explore
```

### 📁 Files involved in this lab

| File | Role in this lab | Do you edit it? |
|---|---|---|
| `app-versions/backend/src/routes.py` | Add business logs to every item endpoint and helper. | Yes |
| `app-versions/backend/src/main.py` | Add request context to the validation warning. | Yes |
| `app-versions/backend/src/logger.py` | Shared logger from the auto logs lab. | No |
| `app-versions/backend/src/instrumentation.py` | Logs pipeline from the auto logs lab. | No |
| `app-versions/backend/src/metrics.py` | Custom business metrics. Leave it unchanged. | No |
| `compose/compose.dev.yaml` | Runs the backend on port `8000` with reload enabled. | No |
| `compose/otel-collector-config.yaml` | Receives OTLP logs and exports them to Loki. | No |

### 📋 Tasks

**1. Update `src/routes.py`**

Add structured business logs throughout the item request flow. Keep the existing metrics and spans. The snippets below show where each log goes.

Confirm the logger import is at the top of the file:

```python
from src.logger import logger
```

**`save_item()` — item saved:**

Add this inside the `save_item` span, after `span.set_attribute("item.id", item["id"])`:

```python
        span.set_attribute("item.id", item["id"])
        logger.debug(
            "Item saved",
            extra={
                "item_id": item["id"],
                "item_name": name,
                "description_length": len(description),
            },
        )
        span.set_status(Status(StatusCode.OK))
```

**`call_other_apis()` — downstream results:**

Log each successful response, and keep the existing failure log:

```python
            try:
                response = requests.get(url, timeout=5)
                span.set_attribute(f"downstream.{url}.status_code", response.status_code)
                if response.ok:
                    logger.info(
                        "Downstream call completed",
                        extra={"url": url, "status_code": response.status_code},
                    )
                else:
                    logger.warning(
                        "Downstream call returned an error",
                        extra={"url": url, "status_code": response.status_code},
                    )
            except requests.RequestException as exc:
                span.record_exception(exc)
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                logger.exception("Downstream call failed", extra={"url": url})
```

**`list_items()` — items listed:**

Add this just before `return items`:

```python
    logger.info("Items listed", extra={"item_count": len(items)})
    return items
```

**`create_item()` — validation and creation:**

Keep the two logs from the auto logs lab, and add a debug log when validation passes:

```python
            if not cleaned_name:
                validation_span.set_status(Status(StatusCode.ERROR, "Empty name"))
                logger.warning(
                    "Validation failed: empty name",
                    extra={"reason": "empty_name"},
                )
                raise HTTPException(status_code=400, detail="Name required")
            logger.debug(
                "Item validation passed",
                extra={"item_name": cleaned_name, "name_length": len(cleaned_name)},
            )
            validation_span.set_status(Status(StatusCode.OK))

        item = save_item(cleaned_name, payload.description)
        call_other_apis()
        span.set_attribute("item.id", item["id"])
        logger.info(
            "Item created",
            extra={"item_id": item["id"], "item_name": cleaned_name},
        )
        span.set_status(Status(StatusCode.OK))
```

**`get_item()` — item fetched or missing:**

```python
    if item is None:
        # ... existing metrics ...
        logger.warning("Item not found", extra={"operation": "get", "item_id": item_id})
        raise HTTPException(status_code=404, detail="Item not found")
    call_other_apis()
    # ... existing metrics ...
    logger.info("Item fetched", extra={"item_id": item_id})
    return item
```

**`update_item()` — item updated or missing:**

```python
    with _lock:
        item = _items.get(item_id)
        if item is None:
            # ... existing metrics ...
            logger.warning(
                "Item not found",
                extra={"operation": "update", "item_id": item_id},
            )
            raise HTTPException(status_code=404, detail="Item not found")
        # ... existing update logic ...
    # ... existing metrics ...
    logger.info(
        "Item updated",
        extra={"item_id": item_id, "item_name": item["name"]},
    )
    return item
```

**`delete_item()` — item deleted or missing:**

```python
    with _lock:
        if item_id not in _items:
            # ... existing metrics ...
            logger.warning(
                "Item not found",
                extra={"operation": "delete", "item_id": item_id},
            )
            raise HTTPException(status_code=404, detail="Item not found")
        del _items[item_id]
    # ... existing metrics ...
    logger.info("Item deleted", extra={"item_id": item_id})
```

**What this step does**

- Each endpoint records its business outcome with fields you can search for later.
- `item_id` is used everywhere, so one Loki query can follow a single item from creation to deletion.
- `logger.debug()` is for internal steps. It appears here because Compose sets `LOG_LEVEL=debug`.
- `logger.info()` is for normal business events.
- `logger.warning()` is for rejected requests and unexpected downstream responses.
- `logger.exception()` is for failures and includes the traceback.
- A log written inside a `with tracer.start_as_current_span(...)` block gets that span's `span_id`. Logs in `list_items()`, `get_item()`, `update_item()`, and `delete_item()` get the automatic HTTP span's ID.

**Rules for `extra` fields**

- Use `str`, `int`, `float`, or `bool` values.
- Avoid reserved `LogRecord` names such as `name`, `message`, `module`, and `filename`. Python raises a `KeyError` for those, which is why the code uses `item_name`.
- Keep field names consistent and in `snake_case`.
- Do not log secrets or sensitive personal data.

**2. Update `src/main.py`**

Add the request path and client IP to the validation warning inside the `validate_request` span:

```python
        logger.warning(
            "Request validation failed",
            extra={
                "reason": "invalid_payload",
                "error_count": len(exc.errors()),
                "path": request.url.path,
                "client_ip": request.client.host if request.client else "unknown",
            },
        )
```

**What this step does**

FastAPI rejects invalid payloads before `routes.py` runs, so this is the only place to log them. `request.client` can be `None`, which is why the code falls back to `"unknown"`.

**3. Deploy**

```bash
cd compose/
docker compose -f compose.dev.yaml up --build backend
```

If the stack is already running, Uvicorn's reload picks up the source changes automatically.

**4. Generate Various Request Types**

```bash
# Successful create
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'

# List, fetch, and update
curl http://localhost:8000/api/items

curl http://localhost:8000/api/items/1

curl -X PUT http://localhost:8000/api/items/1 \
  -H "Content-Type: application/json" \
  -d '{"description": "updated notes"}'

# Validation error handled in main.py (422)
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": ""}'

# Validation error handled in routes.py (400)
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "   "}'

# Delete, then a missing item (404)
curl -X DELETE http://localhost:8000/api/items/1

curl http://localhost:8000/api/items/1
```

Wait about 10–15 seconds for the logs to reach Loki.

**5. Verify in Grafana Loki**

Open Grafana (http://localhost:3000) → Explore → Loki

Query for the item lifecycle:

```logql
{service_name="loving-translation-backend"} | item_id != ""
```

Query for warnings:

```logql
{service_name="loving-translation-backend"} | severity_text="WARN"
```

Query for a specific item:

```logql
{service_name="loving-translation-backend"} | item_id="1"
```

Query for downstream calls:

```logql
{service_name="loving-translation-backend"} | url != ""
```

Loki stores `extra` fields as structured metadata, so these queries do not need `| json`. The log level is in `severity_text`, and Python's `WARNING` is exported as `WARN`.

**6. Practice Log-to-Trace Correlation**

1. Find an `Item created` log.
2. Note its `item_id`.
3. Copy its `trace_id`, then open Explore → Tempo and search for that trace ID.
4. In the trace, find the `create_item` span.
5. Verify the span's `item.id` attribute matches the log's `item_id`.

You can also check `Item saved` against the `save_item` span, and `Downstream call completed` against the `call_other_apis` span.

### 🤖 AI Checkpoint

**Prompt:** "What fields should you add manually to business logs vs what's automatically added by OpenTelemetry?"

**Evaluate the response:** Should explain that manual fields are business identifiers and domain context (`item_id`, `item_name`, `operation`, `reason`, `url`). Automatic fields are `trace_id`, `span_id`, `timestamp`, `service_name`, and the log level.

### 📚 Resources

- [Structured Logging Best Practices](https://opentelemetry.io/docs/specs/otel/logs/)
- [Semantic Conventions for Logs](https://opentelemetry.io/docs/specs/semconv/general/logs/)
- [Python logging extra fields](https://docs.python.org/3/library/logging.html#logging.Logger.debug)
- [Python Logging Instrumentation](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/logging/logging.html)
