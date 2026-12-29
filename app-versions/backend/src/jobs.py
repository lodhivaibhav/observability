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
======================================================================
"""

import json
import os
import uuid

import redis
from fastapi import APIRouter
from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind
from pydantic import BaseModel, Field

from src.logger import logger

router = APIRouter(prefix="/api/jobs", tags=["jobs"])
tracer = trace.get_tracer("loving-translation-backend", "1.0.0")

# Separate from the translation worker queue, so the two practices do not mix.
QUEUE_NAME = os.getenv("JOB_QUEUE", "backend:jobs")

_redis: redis.Redis | None = None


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
        get_redis().lpush(QUEUE_NAME, json.dumps(job))
        logger.info(
            "Job queued",
            extra={"job_id": job_id, "queue": QUEUE_NAME},
        )

    return {"jobId": job_id, "status": "queued"}
