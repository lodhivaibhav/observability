import time
from threading import Lock
from typing import Annotated

import requests
from fastapi import APIRouter, HTTPException, Path
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, Field

from src.logger import logger

# Manual business metrics. Auto-instrumentation already records HTTP status and route.
# These counters record item-specific outcomes such as create, update, and not_found.
from src.metrics import (
    item_request_duration,
    item_requests_counter,
    item_writes_counter,
)

router = APIRouter(prefix="/api/items", tags=["items"])

# Manual tracer for business spans. Auto-instrumentation already traces
# POST /api/items and outbound requests. This tracer names the internal
# steps those libraries cannot see.
# The Tempo service name still comes from service.name in instrumentation.py.
tracer = trace.get_tracer("loving-translation-backend", "1.0.0")

_lock = Lock()
_items: dict[int, dict[str, str | int]] = {}
_next_id = 1


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)


class ItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class Item(BaseModel):
    id: int
    name: str
    description: str


def save_item(name: str, description: str) -> dict[str, str | int]:
    """Internal helper. The manual span makes this call visible in Tempo."""
    global _next_id
    # start_as_current_span creates a child of the current span (create_item).
    # The with-block ends the span automatically, even if an error is raised.
    with tracer.start_as_current_span("save_item") as span:
        # Business attributes. HTTP auto-spans do not know the item name or id.
        span.set_attribute("item.name", name)
        span.set_attribute("item.description_length", len(description))
        with _lock:
            item = {
                "id": _next_id,
                "name": name,
                "description": description,
            }
            _items[_next_id] = item
            _next_id += 1
        span.set_attribute("item.id", item["id"])
        logger.debug(
            "Item saved",
            extra={
                "item_id": item["id"],
                "item_name": name,
                "description_length": len(description),
            },
        )
        # Mark this business step as successful in Tempo.
        span.set_status(Status(StatusCode.OK))
        return item


def call_other_apis() -> None:
    """Call one in-stack API and one external API with requests."""
    # Parent span that groups the two outbound calls. RequestsInstrumentor
    # still creates the automatic GET child spans under this span.
    with tracer.start_as_current_span("call_other_apis") as span:
        for url in (
            "http://frontend:3000/health",
            "https://httpbin.org/get",
        ):
            try:
                response = requests.get(url, timeout=5)
                # Record the downstream result as a custom attribute on this span.
                span.set_attribute(f"downstream.{url}.status_code", response.status_code)
                if response.ok:
                    logger.info(
                        "Downstream call completed",
                        extra={"url": url, "status_code": response.status_code},
                    )
                else:
                    logger.warning(
                        "Downstream call returned an error",
                        extra={"url": url, "status_code": response.status_code},
                    )
            except requests.RequestException as exc:
                # Keep the item API working if a downstream call fails.
                # record_exception stores the error details as a span event.
                # set_status(ERROR) marks the span as failed so Tempo can show it red.
                span.record_exception(exc)
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                logger.exception("Downstream call failed", extra={"url": url})
        # Leave a previous ERROR in place. Only mark OK if every call succeeded.
        if span.status.status_code != StatusCode.ERROR:
            span.set_status(Status(StatusCode.OK))


@router.get("", response_model=list[Item])
def list_items() -> list[dict[str, str | int]]:
    start = time.perf_counter()
    with _lock:
        items = list(_items.values())
    # Count a successful list, then record how long the handler took in milliseconds.
    item_requests_counter.add(1, {"operation": "list", "status": "success"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "list"},
    )
    logger.info("Items listed", extra={"item_count": len(items)})
    return items


@router.post("", response_model=Item, status_code=201)
def create_item(payload: ItemCreate) -> dict[str, str | int]:
    start = time.perf_counter()
    # Parent business span for the whole create. Nested start_as_current_span
    # calls become children of create_item, under the auto POST /api/items span.
    with tracer.start_as_current_span("create_item") as span:
        span.set_attribute("item.name", payload.name)
        span.set_attribute("item.name_length", len(payload.name))
        span.set_attribute("item.has_description", bool(payload.description))

        # Nested manual span for the business validation step.
        with tracer.start_as_current_span("validate_item") as validation_span:
            cleaned_name = payload.name.strip()
            validation_span.set_attribute("item.name_length", len(cleaned_name))
            if not cleaned_name:
                validation_span.set_status(Status(StatusCode.ERROR, "Empty name"))
                logger.warning(
                    "Validation failed: empty name",
                    extra={"reason": "empty_name"},
                )
                raise HTTPException(status_code=400, detail="Name required")
            logger.debug(
                "Item validation passed",
                extra={"item_name": cleaned_name, "name_length": len(cleaned_name)},
            )
            validation_span.set_status(Status(StatusCode.OK))

        # These helpers open their own child spans: save_item and call_other_apis.
        item = save_item(cleaned_name, payload.description)
        call_other_apis()
        span.set_attribute("item.id", item["id"])
        logger.info(
            "Item created",
            extra={"item_id": item["id"], "item_name": cleaned_name},
        )
        span.set_status(Status(StatusCode.OK))

    # A create is both an item operation and a write.
    item_requests_counter.add(1, {"operation": "create", "status": "success"})
    item_writes_counter.add(1, {"operation": "create"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "create"},
    )
    return item


@router.get("/{item_id}", response_model=Item)
def get_item(item_id: Annotated[int, Path(ge=1)]) -> dict[str, str | int]:
    start = time.perf_counter()
    with _lock:
        item = _items.get(item_id)
    if item is None:
        # Missing items are business outcomes. Auto HTTP metrics only see status 404.
        item_requests_counter.add(1, {"operation": "get", "status": "not_found"})
        item_request_duration.record(
            (time.perf_counter() - start) * 1000,
            {"operation": "get"},
        )
        logger.warning("Item not found", extra={"operation": "get", "item_id": item_id})
        raise HTTPException(status_code=404, detail="Item not found")
    call_other_apis()
    item_requests_counter.add(1, {"operation": "get", "status": "success"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "get"},
    )
    logger.info("Item fetched", extra={"item_id": item_id})
    return item


@router.put("/{item_id}", response_model=Item)
def update_item(
    item_id: Annotated[int, Path(ge=1)],
    payload: ItemUpdate,
) -> dict[str, str | int]:
    start = time.perf_counter()
    with _lock:
        item = _items.get(item_id)
        if item is None:
            item_requests_counter.add(1, {"operation": "update", "status": "not_found"})
            item_request_duration.record(
                (time.perf_counter() - start) * 1000,
                {"operation": "update"},
            )
            logger.warning(
                "Item not found",
                extra={"operation": "update", "item_id": item_id},
            )
            raise HTTPException(status_code=404, detail="Item not found")
        if payload.name is not None:
            item["name"] = payload.name
        if payload.description is not None:
            item["description"] = payload.description
    item_requests_counter.add(1, {"operation": "update", "status": "success"})
    item_writes_counter.add(1, {"operation": "update"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "update"},
    )
    logger.info(
        "Item updated",
        extra={"item_id": item_id, "item_name": item["name"]},
    )
    return item


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: Annotated[int, Path(ge=1)]) -> None:
    start = time.perf_counter()
    with _lock:
        if item_id not in _items:
            item_requests_counter.add(1, {"operation": "delete", "status": "not_found"})
            item_request_duration.record(
                (time.perf_counter() - start) * 1000,
                {"operation": "delete"},
            )
            logger.warning(
                "Item not found",
                extra={"operation": "delete", "item_id": item_id},
            )
            raise HTTPException(status_code=404, detail="Item not found")
        del _items[item_id]
    item_requests_counter.add(1, {"operation": "delete", "status": "success"})
    item_writes_counter.add(1, {"operation": "delete"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "delete"},
    )
    logger.info("Item deleted", extra={"item_id": item_id})
