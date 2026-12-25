from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, Field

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
    with _lock:
        return list(_items.values())


@router.post("", response_model=Item, status_code=201)
def create_item(payload: ItemCreate) -> dict[str, str | int]:
    global _next_id
    with _lock:
        item = {
            "id": _next_id,
            "name": payload.name,
            "description": payload.description,
        }
        _items[_next_id] = item
        _next_id += 1
        return item


@router.get("/{item_id}", response_model=Item)
def get_item(item_id: Annotated[int, Path(ge=1)]) -> dict[str, str | int]:
    with _lock:
        item = _items.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.put("/{item_id}", response_model=Item)
def update_item(
    item_id: Annotated[int, Path(ge=1)],
    payload: ItemUpdate,
) -> dict[str, str | int]:
    with _lock:
        item = _items.get(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Item not found")
        if payload.name is not None:
            item["name"] = payload.name
        if payload.description is not None:
            item["description"] = payload.description
        return item


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: Annotated[int, Path(ge=1)]) -> None:
    with _lock:
        if item_id not in _items:
            raise HTTPException(status_code=404, detail="Item not found")
        del _items[item_id]
