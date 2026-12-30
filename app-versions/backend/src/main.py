from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from src.instrumentation import instrument_app, setup_instrumentation

# Create the metrics and traces pipelines before importing routes or metrics.
# Those modules create meters, and meters need the provider to already exist.
# The TracerProvider must also exist before instrument_app() wraps FastAPI.
setup_instrumentation()

from src.jobs import router as jobs_router, start_result_listener
from src.logger import logger
from src.metrics import validation_errors_counter
from src.routes import router

# Manual tracer for the validation span. FastAPI auto-instrumentation already
# traces POST /api/items. This tracer names the business rejection step.
tracer = trace.get_tracer("loving-translation-backend", "1.0.0")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Listen for results from another-backend while this app is running.

    POST /api/jobs returns before the result exists, so the reply cannot be
    received inside that request. This background listener waits on
    backend:results and continues the same trace.
    """
    # Runs once at startup, after the traces pipeline already exists.
    stop_event, thread = start_result_listener()
    yield
    # Runs on shutdown. The listener checks this flag between BRPOP timeouts.
    stop_event.set()
    thread.join(timeout=3)


app = FastAPI(title="Translation Backend", version="1.0.0", lifespan=lifespan)
app.include_router(router)
# POST /api/jobs writes to Redis list backend:jobs.
# another-backend reads that list. See src/jobs.py for the queue
# and the manual trace-context fields.
app.include_router(jobs_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Count invalid payloads, then return FastAPI's normal 422 response.

    This lives in main.py because FastAPI rejects bad bodies before routes.py runs.
    Example: POST /api/items with {"name": ""} never reaches create_item().
    """
    # Manual span so a validation failure is its own business step in Tempo,
    # under the automatic HTTP span. The with-block ends the span automatically.
    with tracer.start_as_current_span("validate_request") as span:
        span.set_attribute("error.type", "invalid_payload")
        # ERROR status marks this rejected request as a failed business step.
        span.set_status(Status(StatusCode.ERROR, "Request validation failed"))
        validation_errors_counter.add(1, {"error_type": "invalid_payload"})
        logger.warning(
            "Request validation failed",
            extra={
                "reason": "invalid_payload",
                "error_count": len(exc.errors()),
                "path": request.url.path,
                "client_ip": request.client.host if request.client else "unknown",
            },
        )
        return await request_validation_exception_handler(request, exc)


# Wrap the finished app last so HTTP auto-metrics and auto-spans include the
# routes and validation handler above. Do not add a second instrument_app() call.
instrument_app(app)

logger.info("Backend started", extra={"port": 8000})
