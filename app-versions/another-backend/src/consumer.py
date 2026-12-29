"""Read jobs from Redis and continue the producer's trace.

======================================================================
REDIS QUEUE + MANUAL CONTEXT PROPAGATION  (receiver side)
======================================================================
This file is the consumer. The backend never calls this service over HTTP.
Jobs arrive only through Redis.

    backend LPUSH backend:jobs
        -> this loop BRPOP waits for a job
        -> process_job() handles it

Redis commands used here:
    BRPOP backend:jobs
        Blocks until a job exists, then returns and deletes that job.
        timeout=1 means stop waiting after 1 second so shutdown can finish.

Why propagation is manual:
    BRPOP returns only the job JSON. Redis does not add a trace header.
    To stay on the backend trace, this file must read _traceContext
    from the job and start process_job with that context as the parent.

How propagation works:
    propagate.extract() rebuilds the backend trace.
    context=remote_ctx makes process_job a child of enqueue_job.
    Both spans then share one trace ID in Tempo.
======================================================================
"""

import json
import logging
import os
import threading

import redis
from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind

logger = logging.getLogger("another-backend")
tracer = trace.get_tracer("another-backend", "1.0.0")

QUEUE_NAME = os.getenv("JOB_QUEUE", "backend:jobs")


def process_job(job: dict) -> None:
    """Continue the trace that the backend stored in the job."""
    # extract() rebuilds the remote context. A missing field starts a new trace.
    remote_ctx = propagate.extract(job.get("_traceContext", {}))

    # context=remote_ctx makes this span a child of the backend enqueue_job span.
    with tracer.start_as_current_span(
        "process_job",
        context=remote_ctx,
        kind=SpanKind.CONSUMER,
        attributes={
            "job.id": job.get("jobId", ""),
            "job.text_length": len(job.get("text", "")),
        },
    ):
        # Written inside process_job, so Loki stores it with the same trace_id
        # as the backend log. job_id matches the field used by the backend.
        logger.info(
            "Processed job %s",
            job.get("jobId"),
            extra={"job_id": job.get("jobId", "")},
        )


def consume_jobs(stop_event: threading.Event) -> None:
    """Wait for jobs until the FastAPI app shuts down."""
    client = redis.Redis(
        host=os.getenv("REDIS_HOST", "redis"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        decode_responses=True,
    )

    while not stop_event.is_set():
        try:
            # Timeout lets the loop notice shutdown instead of blocking forever.
            item = client.brpop(QUEUE_NAME, timeout=1)
            if item is None:
                continue

            _, job_json = item
            process_job(json.loads(job_json))
        except Exception:
            logger.exception("Failed to process a queued job")


def start_consumer() -> tuple[threading.Event, threading.Thread]:
    """Start the Redis consumer on a background thread."""
    stop_event = threading.Event()
    thread = threading.Thread(
        target=consume_jobs,
        args=(stop_event,),
        name="job-consumer",
        daemon=True,
    )
    thread.start()
    return stop_event, thread
