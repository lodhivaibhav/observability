# FastAPI backend

Small in-memory items API for local development.

Course lab for automatic metrics: [lab-metrics-auto.md](lab-metrics-auto.md)

Course lab for manual business metrics: [lab-metrics-manual.md](lab-metrics-manual.md)

Course lab for automatic traces: [lab-traces-auto.md](lab-traces-auto.md)

Course lab for manual traces: [lab-traces-manual.md](lab-traces-manual.md)

Course lab for automatic logs: [lab-logs-auto.md](lab-logs-auto.md)

Course lab for manual logs: [lab-logs-manual.md](lab-logs-manual.md)

Course lab for log-to-trace correlation: [lab-logs-traces-correlation.md](lab-logs-traces-correlation.md)

## Files

- `src/main.py` — starts the metrics and traces pipelines, creates the FastAPI app, counts validation errors, and records a `validate_request` span for rejected payloads.
- `src/instrumentation.py` — creates the MeterProvider, TracerProvider, and LoggerProvider, then exports metrics, traces, and logs to the Collector.
- `src/logger.py` — shared logger with JSON console output.
- `src/metrics.py` — defines the custom item counters and duration histogram.
- `src/routes.py` — item APIs. Records the custom metrics, opens manual business spans, calls an internal helper, and uses `requests` for outbound HTTP.
- `src/jobs.py` — queues a job on Redis and injects the current trace into `_traceContext` for `another-backend`.
- `requirements.txt` — FastAPI packages plus the OpenTelemetry packages.
- `Dockerfile` — production image. Copies the source into the image.
- `Dockerfile.dev` — development image. Source is mounted by Compose for reload.

## APIs

- `GET /health`
- `GET /api/items`
- `POST /api/items`
- `GET /api/items/{id}`
- `PUT /api/items/{id}`
- `DELETE /api/items/{id}`
- `POST /api/jobs`
- `GET /api/jobs/{job_id}`

Interactive docs: http://localhost:8000/docs

## Run with Compose

From the `compose/` folder:

```bash
docker compose -f compose.dev.yaml up --build
```

## Example requests

```bash
curl http://localhost:8000/health

curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'

curl http://localhost:8000/api/items

curl http://localhost:8000/api/items/1

curl -X POST http://localhost:8000/api/jobs \
  -H "Content-Type: application/json" \
  -d '{"text": "hello"}'

# Use the jobId from the POST response.
curl http://localhost:8000/api/jobs/<job-id>
```

`POST /api/items` also calls the internal `save_item()` helper, then uses `requests` to call:
- `GET http://frontend:3000/health`
- `GET https://httpbin.org/get`

Rebuild after `requirements.txt` changes: `docker compose -f compose.dev.yaml up --build`.

