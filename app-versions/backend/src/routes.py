import time
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, Field

# Manual business metrics. Auto-instrumentation already records HTTP status and route.
# These counters record item-specific outcomes such as create, update, and not_found.
from src.metrics import (
    item_request_duration,
    item_requests_counter,
    item_writes_counter,
)

router = APIRouter(prefix="/api/items", tags=["items"])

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
    return items


@router.post("", response_model=Item, status_code=201)
def create_item(payload: ItemCreate) -> dict[str, str | int]:
    global _next_id
    start = time.perf_counter()
    with _lock:
        item = {
            "id": _next_id,
            "name": payload.name,
            "description": payload.description,
        }
        _items[_next_id] = item
        _next_id += 1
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
        raise HTTPException(status_code=404, detail="Item not found")
    item_requests_counter.add(1, {"operation": "get", "status": "success"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "get"},
    )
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
            raise HTTPException(status_code=404, detail="Item not found")
        del _items[item_id]
    item_requests_counter.add(1, {"operation": "delete", "status": "success"})
    item_writes_counter.add(1, {"operation": "delete"})
    item_request_duration.record(
        (time.perf_counter() - start) * 1000,
        {"operation": "delete"},
    )
