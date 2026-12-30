"""Queue a job for another-backend and carry the current trace with it.

======================================================================
REDIS QUEUE + MANUAL CONTEXT PROPAGATION  (sender side)
======================================================================
This file is the producer. It does not call another-backend over HTTP.

    POST /api/jobs
        -> open span enqueue_job
        -> put the job JSON on Redis list backend:jobs
        -> another-backend later reads that list with BRPOP

Redis is only a mailbox:
    LPUSH  adds one job to the list
    BRPOP  waits until a job is available, then removes it

Why propagation is manual:
    An HTTP call can carry the trace in a traceparent header.
    A Redis message has no headers, so the trace ID is lost unless
    this file writes it into the job JSON as _traceContext.

How propagation works:
    propagate.inject() copies the active span into _traceContext.
    another-backend reads _traceContext and continues the same trace.

Return trip:
    another-backend LPUSHes the finished result to backend:results.
    A background listener in this file BRPOPs that list, extracts the
    result's _traceContext, and starts process_result under process_job.
======================================================================
"""

import json
import os
import threading
import uuid

import redis
from fastapi import APIRouter, HTTPException
from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind
from pydantic import BaseModel, Field

from src.logger import logger

router = APIRouter(prefix="/api/jobs", tags=["jobs"])
tracer = trace.get_tracer("loving-translation-backend", "1.0.0")

# Separate from the translation worker queue, so the two practices do not mix.
QUEUE_NAME = os.getenv("JOB_QUEUE", "backend:jobs")
RESULT_QUEUE = os.getenv("RESULT_QUEUE", "backend:results")

_redis: redis.Redis | None = None
# The request thread and the result listener both touch _results.
_lock = threading.Lock()
# job_id -> saved status. "pending" until the result listener stores the reply.
_results: dict[str, dict[str, str]] = {}


class JobCreate(BaseModel):
    text: str = Field(min_length=1, max_length=200)


def get_redis() -> redis.Redis:
    """Open one Redis connection and reuse it."""
    global _redis
    if _redis is None:
        _redis = redis.Redis(
            host=os.getenv("REDIS_HOST", "redis"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            decode_responses=True,
        )
    return _redis


@router.post("", status_code=202)
def enqueue_job(payload: JobCreate) -> dict[str, str]:
    """Push a job to Redis. another-backend reads it later."""
    job_id = str(uuid.uuid4())

    # PRODUCER marks the span that sends work to a queue.
    with tracer.start_as_current_span("enqueue_job", kind=SpanKind.PRODUCER) as span:
        span.set_attribute("job.id", job_id)
        span.set_attribute("job.queue", QUEUE_NAME)

        # WHY this block exists:
        # another-backend never receives this HTTP request. It only sees the
        # JSON that Redis stores. Redis does not copy HTTP headers, and it
        # does not copy the current OpenTelemetry span. If this block does
        # nothing, another-backend starts a brand new trace. Tempo then shows
        # enqueue_job and process_job as two unrelated traces.
        #
        # WHAT inject() does:
        # It reads the span that is active right now, which is enqueue_job,
        # and writes that span's trace ID and span ID into a plain dictionary.
        # After inject(), trace_context looks like:
        #   {"traceparent": "00-<trace-id>-<enqueue_job-span-id>-01"}
        # inject() does not send anything to Redis. It only fills the dict.
        #
        # WHY the empty dict:
        # propagate.inject() needs a carrier to write into. For HTTP that
        # carrier is the request headers. Here the carrier is trace_context.
        #
        # WHY it must run inside the with-block:
        # inject() copies the currently active span. Inside this with-block,
        # that span is enqueue_job. If inject() ran after the with-block,
        # enqueue_job would already be finished, and the saved parent would
        # be wrong or missing.
        #
        trace_context: dict[str, str] = {}
        propagate.inject(trace_context)

        job = {
            "jobId": job_id,
            "text": payload.text,
            # WHAT this field is for:
            # Redis stores only this JSON. Putting _traceContext on the job
            # is how the trace ID travels with the work. another-backend
            # later reads job["_traceContext"] and continues this same trace.
            # Without this field, the consumer has no parent span to attach to.
            "_traceContext": trace_context,
        }
        # Record pending before the push, so a fast result cannot arrive
        # before this job ID is known.
        with _lock:
            _results[job_id] = {"jobId": job_id, "status": "pending"}
        get_redis().lpush(QUEUE_NAME, json.dumps(job))
        logger.info(
            "Job queued",
            extra={"job_id": job_id, "queue": QUEUE_NAME},
        )

    return {"jobId": job_id, "status": "queued"}


@router.get("/{job_id}")
def get_job(job_id: str) -> dict[str, str]:
    """Return the saved result, or pending if another-backend has not replied.

    This only reads memory. It does not talk to Redis.
    This HTTP call is separate from the original POST, so it gets its own trace.
    """
    with _lock:
        saved = _results.get(job_id)
    # No POST created this ID, so there is nothing to wait for.
    if saved is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return saved


def receive_result(result: dict) -> None:
    """Continue the trace that another-backend stored in the result."""
    # extract() rebuilds the remote parent. That parent is process_job,
    # because another-backend injected while process_job was still active.
    # A missing _traceContext starts a new trace instead of raising.
    remote_ctx = propagate.extract(result.get("_traceContext", {}))

    # New span, same trace ID. CONSUMER marks work taken from the result queue.
    with tracer.start_as_current_span(
        "process_result",
        context=remote_ctx,
        kind=SpanKind.CONSUMER,
        attributes={"job.id": result.get("jobId", "")},
    ):
        job_id = result.get("jobId", "")
        # Replace "pending" so GET /api/jobs/{job_id} can return the answer.
        with _lock:
            _results[job_id] = {
                "jobId": job_id,
                "status": result.get("status", "completed"),
                "result": result.get("result", ""),
            }
        # Written inside process_result, so it shares the trace_id of Job queued.
        logger.info(
            "Result received",
            extra={"job_id": job_id, "status": result.get("status", "")},
        )


def listen_for_results(stop_event: threading.Event) -> None:
    """Wait for results until the FastAPI app shuts down.

    This is the second listener. another-backend listens on backend:jobs.
    This one listens on backend:results, because POST /api/jobs has already
    returned by the time the result exists.
    """
    # A separate connection, because BRPOP blocks and must not share the
    # connection used by POST /api/jobs.
    client = redis.Redis(
        host=os.getenv("REDIS_HOST", "redis"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        decode_responses=True,
    )

    while not stop_event.is_set():
        try:
            # BRPOP waits for a result, then removes it from the list.
            # timeout=1 lets the loop notice shutdown.
            item = client.brpop(RESULT_QUEUE, timeout=1)
            if item is None:
                continue
            # brpop returns (list name, value). Only the JSON value is needed.
            _, result_json = item
            receive_result(json.loads(result_json))
        except Exception:
            # Keep listening. One bad result must not stop the thread.
            logger.exception("Failed to receive a job result")


def start_result_listener() -> tuple[threading.Event, threading.Thread]:
    """Start the result listener on a background thread.

    daemon=True means the thread does not keep the process alive by itself.
    The stop event is how shutdown asks the loop to finish.
    """
    stop_event = threading.Event()
    thread = threading.Thread(
        target=listen_for_results,
        args=(stop_event,),
        name="result-listener",
        daemon=True,
    )
    thread.start()
    return stop_event, thread
