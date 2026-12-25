# FastAPI backend

Small in-memory items API for local development.

Course lab for automatic metrics: [lab-metrics-auto.md](lab-metrics-auto.md)

Course lab for manual business metrics: [lab-metrics-manual.md](lab-metrics-manual.md)

Course lab for automatic traces: [lab-traces-auto.md](lab-traces-auto.md)

## Files

- `src/main.py` — starts the metrics and traces pipelines, creates the FastAPI app, and counts validation errors.
- `src/instrumentation.py` — creates the MeterProvider and TracerProvider, then exports metrics and traces to the Collector.
- `src/metrics.py` — defines the custom item counters and duration histogram.
- `src/routes.py` — item APIs. Records the custom metrics around each operation.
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
```
