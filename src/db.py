from __future__ import annotations

import asyncio

from supabase import AsyncClient, create_async_client

from src.config import get_settings

_client: AsyncClient | None = None
_client_lock = asyncio.Lock()


async def get_client() -> AsyncClient:
    global _client

    if _client is not None:
        return _client

    async with _client_lock:
        if _client is None:
            settings = get_settings()
            _client = await create_async_client(
                str(settings.supabase_url),
                settings.supabase_service_role_key.get_secret_value(),
            )

    return _client


async def close_client() -> None:
    global _client

    if _client is None:
        return

    auth_client = getattr(_client, "auth", None)
    close = getattr(auth_client, "close", None)
    if close is not None:
        result = close()
        if hasattr(result, "__await__"):
            await result

    _client = None
