"""A connector: calls an external ticket API with a stored token and mirrors to-dos."""

from __future__ import annotations

import httpx
from app.services.extensions.sdk import (
    EventSubscription,
    ExtensionContext,
    ExtensionJob,
    ExtensionMigration,
    require_permission,
)
from fastapi import APIRouter, Depends

KEY = "local-hello"
CONFIGURE = f"ext.{KEY}.configure"
TRACKER = "https://tracker.example.com/api/v2"

router = APIRouter()
_ctx: ExtensionContext | None = None


async def _client() -> httpx.AsyncClient:
    assert _ctx is not None
    token = await _ctx.get_secret("tracker_token")
    return httpx.AsyncClient(
        base_url=TRACKER, headers={"Authorization": f"Bearer {token}"}, timeout=20
    )


@router.post("/test-connection", dependencies=[Depends(require_permission(CONFIGURE))])
async def test_connection() -> dict[str, bool]:
    async with await _client() as client:
        response = await client.get("/me")
    return {"ok": response.status_code == 200}


async def on_todo(event: dict) -> None:
    async with await _client() as client:
        await client.post("/tickets", json={"title": event.get("title", "")})


async def sync() -> None:
    assert _ctx is not None
    todos = await _ctx.todos.list()
    async with await _client() as client:
        for todo in todos:
            await client.put(f"/tickets/{todo.id}", json={"done": todo.status == "done"})


class ConnectorExtension:
    key = KEY
    sdk_version = "1.23"

    def get_router(self) -> APIRouter:
        return router

    def get_permissions(self) -> dict[str, str]:
        return {CONFIGURE: "Configure the ticket connector"}

    def get_migrations(self) -> list[ExtensionMigration]:
        return []

    def get_jobs(self) -> list[ExtensionJob]:
        return [ExtensionJob(name="sync", handler=sync, cron="*/15 * * * *")]

    def get_event_handlers(self) -> list[EventSubscription]:
        return [EventSubscription(prefix="todo.", handler=on_todo)]

    async def on_startup(self, ctx: ExtensionContext) -> None:
        global _ctx
        _ctx = ctx


extension = ConnectorExtension()
