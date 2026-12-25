# Lab: Backend Metrics - Auto-Instrumentation

### 🎯 Lab Goal

Enable automatic metrics collection for the FastAPI backend server.

### 📝 What You'll Learn

OpenTelemetry's FastAPI auto-instrumentation automatically tracks HTTP request counts, duration histograms, active requests, and request/response sizes without writing any metric code. `SystemMetricsInstrumentor` adds process metrics such as CPU and memory.

The backend does **not** talk to Prometheus. It sends metrics to the OpenTelemetry Collector. Prometheus scrapes the Collector.

```
curl / FastAPI request
        │
        ▼
backend container  --OTLP HTTP-->  otel-collector:4318/v1/metrics
                                          │
                                          ▼
                                   Collector :8889
                                          │
                                          ▼
                                     Prometheus :9090
```

### 📁 Files involved in this lab

These files take part in instrumentation. Some you edit, some already exist and only need to keep working.

| File | Role in this lab | Do you edit it? |
|---|---|---|
| `app-versions/backend/requirements.txt` | Lists the Python packages installed into the image. Adding OpenTelemetry packages here makes them available to the app. | Yes |
| `app-versions/backend/src/instrumentation.py` | New file. Builds the metrics pipeline, names the service, starts process metrics, and wraps FastAPI so HTTP metrics are recorded. | Yes, create it |
| `app-versions/backend/src/main.py` | App entry point. It must call instrumentation when the server starts, then create the FastAPI app and attach auto-instrumentation. | Yes |
| `app-versions/backend/src/routes.py` | Existing item APIs. Auto-instrumentation records requests to these routes. No metric code is added here. | No |
| `app-versions/backend/Dockerfile.dev` | Builds the development image. It installs `requirements.txt` at build time. Source code is mounted later, but packages are not. | No |
| `app-versions/backend/Dockerfile` | Production image. Same package install step as the development image. | No |
| `compose/compose.dev.yaml` | Starts the backend with `Dockerfile.dev`, mounts `src/` so code changes reload, and publishes port `8000`. | No |
| `compose/compose.app.yaml` | Defines the backend service on the `app` network. The Collector is also on `app`, so the backend can reach `otel-collector`. | No |
| `compose/otel-collector-config.yaml` | Receives OTLP metrics and exposes them on port `8889` for Prometheus. | No |
| `compose/prometheus.yaml` | Tells Prometheus to scrape the Collector. It does not scrape the backend. | No |

### 📋 Tasks

**1. Install OpenTelemetry Packages**

Open `app-versions/backend/requirements.txt` and add the OpenTelemetry packages. Keep the existing FastAPI lines:

```txt
fastapi==0.115.12
uvicorn[standard]==0.34.2
pydantic==2.11.3
opentelemetry-api==1.40.0
opentelemetry-sdk==1.40.0
opentelemetry-exporter-otlp-proto-http==1.40.0
opentelemetry-instrumentation-fastapi==0.61b0
opentelemetry-instrumentation-system-metrics==0.61b0
```

**What this step does**

This file is the package list for the backend image. Docker runs `pip install -r requirements.txt` while building. If a library is missing here, `instrumentation.py` will fail with `ModuleNotFoundError`.

**What each new package is for**

- `opentelemetry-api` — the public metrics API used by instrumentors.
- `opentelemetry-sdk` — the real metrics engine: `MeterProvider` and the periodic exporter.
- `opentelemetry-exporter-otlp-proto-http` — sends metrics to the Collector over HTTP on port `4318`.
- `opentelemetry-instrumentation-fastapi` — records HTTP metrics for every FastAPI request.
- `opentelemetry-instrumentation-system-metrics` — records process metrics such as CPU and memory.

These versions match the Python worker labs in this course.

**2. Create `src/instrumentation.py`**

Create `app-versions/backend/src/instrumentation.py`:

```python
"""OpenTelemetry metrics setup for the FastAPI backend."""

from fastapi import FastAPI
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource


def setup_instrumentation() -> None:
    """Configure the metrics pipeline and start process metrics."""
    resource = Resource.create({"service.name": "translation-backend"})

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

    # Auto-collect process and system metrics: CPU, memory, GC.
    SystemMetricsInstrumentor().instrument()


def instrument_app(app: FastAPI) -> None:
    """Attach FastAPI auto-instrumentation after the app is created."""
    FastAPIInstrumentor.instrument_app(app)
```

**What this file does**

This is the only new Python file in the lab. It does not define routes. It prepares OpenTelemetry so that later requests and process activity produce metrics.

**What each part does**

- `Resource.create({"service.name": "translation-backend"})`  
  Gives every metric a service name. In Prometheus this becomes `exported_job="translation-backend"`.

- `OTLPMetricExporter(endpoint="http://otel-collector:4318/v1/metrics")`  
  Sends metrics to the Collector container. Use the Docker service name `otel-collector`, not `localhost`. Inside the backend container, `localhost` is the backend itself.

- `PeriodicExportingMetricReader(..., export_interval_millis=10000)`  
  Collects metrics in memory and pushes them every 10 seconds. A request does not appear in Prometheus instantly. Wait for the next export.

- `MeterProvider(...)`  
  The metrics pipeline. Instrumentors write measurements here. Without this provider, auto-instrumentation has nowhere to store metrics.

- `metrics.set_meter_provider(meter_provider)`  
  Makes this pipeline the global one. This must run **before** `SystemMetricsInstrumentor().instrument()` and `FastAPIInstrumentor.instrument_app(app)`. If the provider is set later, metrics can be dropped.

- `SystemMetricsInstrumentor().instrument()`  
  Starts collecting process metrics automatically. No HTTP request is required for these. Example: `system_cpu_time_seconds_total`.

- `FastAPIInstrumentor.instrument_app(app)`  
  Wraps the FastAPI app. After this, each request records HTTP metrics such as duration, status code, and route. You do not add counters inside `routes.py`.

**3. Update `src/main.py`**

`src/main.py` is the file Uvicorn loads (`src.main:app`). Instrumentation only runs if this file calls it at startup.

Call metrics setup before creating the app, then instrument the app after the routes are registered:

```python
from fastapi import FastAPI

from src.instrumentation import instrument_app, setup_instrumentation
from src.routes import router

setup_instrumentation()

app = FastAPI(title="Translation Backend", version="1.0.0")
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


instrument_app(app)
```

**What this file does after the change**

1. `setup_instrumentation()` starts the metrics pipeline and process metrics.
2. `FastAPI(...)` creates the app.
3. `include_router(router)` and `/health` register the same APIs as before.
4. `instrument_app(app)` wraps that finished app so HTTP metrics are recorded.

**Why the order matters**

Unlike the Node.js lab, FastAPI instrumentation wraps an existing app object. Create `app` first, then call `instrument_app(app)`.

`setup_instrumentation()` must run before `instrument_app(app)`, because FastAPI auto-instrumentation needs the `MeterProvider` to already exist.

`src/routes.py` stays unchanged. Those handlers still only manage items. The instrumentation wrapper sits in front of them and records the request.

**4. Deploy**

```bash
cd compose/
docker compose -f compose.dev.yaml up --build
```

**What this step does**

Compose builds the backend image and starts the stack. `--build` is required because the new packages are in `requirements.txt`, and both Dockerfiles install that file at **image build** time:

```dockerfile
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
```

`compose.dev.yaml` mounts `src/` so edits to `main.py` and `instrumentation.py` reload. It does **not** mount `requirements.txt`. Changing packages without `--build` leaves the old image, which still lacks OpenTelemetry.

**What each runtime file does when the stack starts**

- `Dockerfile.dev` starts Uvicorn with `--reload`.
- `compose.dev.yaml` maps host port `8000` to the backend.
- `compose.app.yaml` puts the backend on the `app` network with the Collector.
- The backend exports to `http://otel-collector:4318/v1/metrics`.
- The Collector exposes those metrics on `:8889`.
- Prometheus scrapes the Collector, using the existing job in `prometheus.yaml`.

The backend stays on the `app` network. Do not add the backend to Prometheus scrape config, and do not put it on the `observability` network.

**5. Generate Traffic**

Send a few requests so the HTTP metrics have values:

```bash
curl http://localhost:8000/health

curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'

curl http://localhost:8000/api/items

curl http://localhost:8000/api/items/1
```

**What this step does**

Process metrics can appear with no traffic, because `SystemMetricsInstrumentor` samples the process on its own. HTTP metrics need requests.

Each `curl` hits FastAPI. `FastAPIInstrumentor` records:

- that a request happened
- how long it took
- the method, status code, and route

Wait about 10 seconds for the first metrics export.

**6. Verify in Prometheus**

Open http://localhost:9090, query:

- `http_server_duration_milliseconds_count{exported_job="translation-backend"}`
- `rate(http_server_duration_milliseconds_count{exported_job="translation-backend"}[1m])`
- `http_server_active_requests{exported_job="translation-backend"}`
- `system_cpu_time_seconds_total{exported_job="translation-backend"}`

**What these queries check**

- The first query shows how many requests were recorded.
- The `rate(...)` query shows request traffic over the last minute.
- `http_server_active_requests` shows requests in progress.
- `system_cpu_time_seconds_total` shows that process metrics are flowing, even without more `curl` calls.

Expected: series labelled `exported_job="translation-backend"`. Request-duration series also include labels such as `http_method`, `http_status_code`, and `http_target`. For a parameterized route, `http_target` is the route template, for example `/api/items/{item_id}`.

If the queries are empty:

1. Confirm the backend was rebuilt after `requirements.txt` changed.
2. Confirm `setup_instrumentation()` and `instrument_app(app)` run in `src/main.py`.
3. Send traffic again and wait 10 seconds.
4. In Prometheus, look for `exported_job="translation-backend"`, not a backend scrape target.

### 🤖 AI Checkpoint

**Prompt:** "What HTTP metrics are automatically generated by OpenTelemetry FastAPI auto-instrumentation? What labels are included?"

**Evaluate the response:** Should mention `http.server.duration` (exported to Prometheus as `http_server_duration_milliseconds`), `http.server.active_requests`, request and response size metrics, and labels such as `http_method`, `http_status_code`, and `http_target`.

### 📚 Resources

- [OpenTelemetry Python SDK](https://opentelemetry.io/docs/languages/python/)
- [FastAPI Instrumentation](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/fastapi/fastapi.html)
- [System Metrics Instrumentation](https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/system_metrics/system_metrics.html)
