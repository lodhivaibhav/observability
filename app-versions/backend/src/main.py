from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError

from src.instrumentation import instrument_app, setup_instrumentation

# Create the metrics pipeline before importing routes or metrics.
# Those modules create meters, and meters need the provider to already exist.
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
    """Count invalid payloads, then return FastAPI's normal 422 response.

    This lives in main.py because FastAPI rejects bad bodies before routes.py runs.
    Example: POST /api/items with {"name": ""} never reaches create_item().
    """
    validation_errors_counter.add(1, {"error_type": "invalid_payload"})
    return await request_validation_exception_handler(request, exc)


# Wrap the finished app last so HTTP auto-metrics include the routes and handler above.
instrument_app(app)
