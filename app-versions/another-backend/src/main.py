"""FastAPI app that consumes jobs queued by the backend.

======================================================================
REDIS CONSUMER STARTUP
======================================================================
This service has two jobs:
    1. Serve GET /health over HTTP on port 8001.
    2. Keep a background thread running that reads Redis.

The HTTP server does not receive the queued jobs. The lifespan function
starts consumer.py when the app starts, and stops that thread on shutdown.

Flow:
    backend --LPUSH--> Redis list backend:jobs --BRPOP--> this consumer
    this consumer --LPUSH--> Redis list backend:results --BRPOP--> backend

Trace setup must run before the consumer starts, otherwise process_job
has no TracerProvider to write spans to.
======================================================================
"""

import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.instrumentation import instrument_app, setup_instrumentation

# Configure console logging first. basicConfig() does nothing if the root
# logger already has a handler, and setup_instrumentation() adds one.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

# The traces and logs pipelines must exist before the consumer starts.
setup_instrumentation()

from src.consumer import start_consumer


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start the Redis consumer with the app, and stop it on shutdown."""
    stop_event, thread = start_consumer()
    yield
    stop_event.set()
    thread.join(timeout=3)


app = FastAPI(title="Another Backend", version="1.0.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


instrument_app(app)
