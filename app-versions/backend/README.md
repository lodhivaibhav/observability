# FastAPI backend

Small in-memory items API for local development.

Course lab for automatic metrics: [lab-metrics-auto.md](lab-metrics-auto.md)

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
