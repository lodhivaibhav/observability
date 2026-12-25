# Lab: Backend Traces - Auto-Instrumentation

### 🎯 Lab Goal

Enable automatic trace generation for HTTP requests in the FastAPI backend.

### 📝 What You'll Learn

Auto-instrumentation creates a span for each FastAPI HTTP request, plus child spans for the ASGI receive and send events. Those spans show the request flow and parent-child relationship without writing span code in `routes.py`.

The backend does **not** use Redis. Item data is stored in memory, so this lab traces HTTP only. Redis spans belong to the frontend and worker labs.

Complete the metrics labs first. This lab adds a trace pipeline beside the existing metrics pipeline. It does not replace metrics.

```
curl / FastAPI request
        │
        ▼
FastAPIInstrumentor creates HTTP spans
        │
        ▼
backend container  --OTLP HTTP-->  otel-collector:4318/v1/traces
                                          │
                                          ▼
                                        Tempo
                                          │
                                          ▼
                                   Grafana Explore
```

### 📁 Files involved in this lab

| File | Role in this lab | Do you edit it? |
|---|---|---|
| `app-versions/backend/src/instrumentation.py` | Add the trace pipeline: `TracerProvider`, span processor, and OTLP trace exporter. Keep the existing metrics setup. | Yes |
| `app-versions/backend/src/main.py` | Already calls `setup_instrumentation()` first and `instrument_app(app)` last. That order is what lets FastAPI spans use the new tracer. | No |
| `app-versions/backend/src/routes.py` | Item APIs. Auto-instrumentation traces these requests. No span code is added here. | No |
| `app-versions/backend/src/metrics.py` | Custom business metrics from the previous lab. Leave it unchanged. | No |
| `app-versions/backend/requirements.txt` | Already includes `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`. Those packages can export traces. No new package is required. | No |
| `app-versions/backend/Dockerfile.dev` | Development image. `src/` is mounted, so Python edits reload. | No |
| `compose/compose.dev.yaml` | Runs the backend on port `8000`. | No |
| `compose/otel-collector-config.yaml` | Receives OTLP traces on port `4318` and exports them to Tempo. | No |
| `compose/tempo-config.yaml` | Tempo stores the traces. | No |
| `compose/grafana-datasources.yaml` | Registers Tempo in Grafana. | No |

### 📋 Tasks

**1. Update `src/instrumentation.py`**

No new package install is required. The metrics lab already added the SDK and the OTLP HTTP exporter. That exporter can send both metrics and traces.

Open `app-versions/backend/src/instrumentation.py` and add the trace imports:

```python
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
```

Then add the trace pipeline inside `setup_instrumentation()`, after the metrics provider is set. Keep the existing metrics code:

```python
"""OpenTelemetry metrics and traces pipeline for the FastAPI backend."""

from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def setup_instrumentation() -> None:
    """Configure the metrics and traces pipelines."""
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

    # --- Traces pipeline (new) ---
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(
                endpoint="http://otel-collector:4318/v1/traces",
            )
        )
    )
    trace.set_tracer_provider(tracer_provider)


def instrument_app(app: FastAPI) -> None:
    """Attach FastAPI auto-instrumentation after the app is created."""
    FastAPIInstrumentor.instrument_app(app)
```

**What this step does**

`instrumentation.py` already builds metrics. This step adds traces to the same file.

**What each new part does**

- `Resource.create({"service.name": "loving-translation-backend"})`  
  The same service name is attached to traces. In Grafana Tempo, search for this name.

- `TracerProvider(resource=resource)`  
  The traces pipeline. Without it, `FastAPIInstrumentor` has nowhere to export spans.

- `OTLPSpanExporter(endpoint="http://otel-collector:4318/v1/traces")`  
  Sends finished spans to the Collector. Use `/v1/traces`, not `/v1/metrics`. Use the Docker name `otel-collector`, not `localhost`.

- `BatchSpanProcessor(...)`  
  Collects spans and exports them in batches. A request may take a few seconds to appear in Tempo.

- `trace.set_tracer_provider(tracer_provider)`  
  Makes this the global tracer. This must run **before** requests are served. `main.py` already calls `setup_instrumentation()` at startup, then `instrument_app(app)`.

- `FastAPIInstrumentor.instrument_app(app)`  
  Already present from the metrics lab. Once a real `TracerProvider` exists, the same wrapper starts creating HTTP spans. You do not add a second `instrument_app()` call.

**Why `main.py` does not change**

`main.py` already does the required order:

1. `setup_instrumentation()` now creates both providers.
2. Routes and the validation handler are registered.
3. `instrument_app(app)` wraps the app.

`routes.py` stays unchanged. Auto-instrumentation sits in front of those handlers and records the HTTP span.

**2. Deploy**

If the backend container is already running, the mounted `src/` folder reloads the Python change. Restart if reload does not pick it up:

```bash
cd compose/
docker compose -f compose.dev.yaml up --build
```

**What this step does**

This lab changes Python only. No new package is added, so a rebuild is optional when the stack is already running from the metrics labs.

The backend stays on the `app` network. It sends traces to the Collector. Grafana reads traces from Tempo. Do not point Grafana at the backend container.

**3. Generate Traffic**

```bash
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'

curl http://localhost:8000/api/items

curl http://localhost:8000/api/items/1
```

**What this step does**

Each request creates one trace. FastAPI auto-instrumentation records:

- the HTTP method and route
- the status code
- how long the request took
- child spans for reading the request body and writing the response

Wait a few seconds for the batch processor to export the spans.

**4. Verify in Grafana Tempo**

Open Grafana (http://localhost:3000) → Explore → Tempo

Search for the `loving-translation-backend` service traces.

Expected span hierarchy for `POST /api/items`:

```
POST /api/items
  ├─ POST /api/items http receive
  ├─ save_item
  ├─ GET
  ├─ GET
  └─ POST /api/items http send
```

**What this hierarchy means**

- The parent span is the FastAPI HTTP request.
- `http receive` is the ASGI event that reads the request body.
- `http send` is the ASGI event that writes the response.
- `save_item` is the internal helper call. FastAPI auto-instrumentation does not create this span.
- The two `GET` spans are outbound `requests` calls to the frontend health API and `httpbin.org`.
- These child spans share the same trace ID as the parent request.

There are no Redis child spans in this backend. The item list lives in process memory.

**5. Examine Span Attributes**

Click on the parent HTTP span and check the default attributes from this course's Python instrumentation:

- `http.method`: `POST` or `GET`
- `http.route`: `/api/items` or `/api/items/{item_id}`
- `http.status_code`: `201` for create, `200` for a successful read
- `http.target`: the request path, for example `/api/items/1`
- `http.scheme`: `http`

Click on a child span and check that it belongs to the same trace ID as the parent.

If you set `OTEL_SEMCONV_STABILITY_OPT_IN=http`, the attribute names change to the newer conventions: `http.request.method`, `http.route`, and `http.response.status_code`. This course does not set that variable, so expect the older names above.

If no backend traces appear:

1. Confirm `setup_instrumentation()` creates the `TracerProvider` and calls `trace.set_tracer_provider(...)`.
2. Confirm the exporter endpoint is `http://otel-collector:4318/v1/traces`.
3. Send traffic again and wait a few seconds.
4. In Tempo, search for `loving-translation-backend`, the `service.name` in `instrumentation.py`.

### 🤖 AI Checkpoint

**Prompt:** "What operations are automatically traced by FastAPI auto-instrumentation? How do they form parent-child relationships?"

**Evaluate the response:** Should explain that FastAPI creates a parent span for each HTTP request, ASGI receive and send events can appear as child spans, and the instrumentation uses the current request context to link those spans automatically. A complete answer should also note that this backend has no Redis client, so Redis spans are not expected here.

### 📚 Resources

- [OpenTelemetry Python traces](https://opentelemetry.io/docs/languages/python/instrumentation/#traces)
- [FastAPI Instrumentation](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/fastapi/fastapi.html)
- [ASGI Instrumentation](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/asgi/asgi.html)
