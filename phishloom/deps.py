from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import AsyncGenerator

import aiosqlite
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader

from phishloom.db.engine import get_db
from phishloom.db.migrations import run_migrations

# Local dev reads .env; Docker Compose injects the same variables itself.
load_dotenv()

logger = logging.getLogger(__name__)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class AppResources:
    def __init__(self) -> None:
        self.db_path: str = os.environ.get(
            "DATABASE_URL", "sqlite+aiosqlite:///app/data/phishloom.db"
        ).replace("sqlite+aiosqlite:///", "")
        self.gophish_url: str = os.environ.get("GOPHISH_URL", "https://gophish:3333")
        self.gophish_api_key: str = os.environ.get("GOPHISH_API_KEY", "")
        self.evilginx_container: str = os.environ.get("EVILGINX_CONTAINER", "evilginx")
        self.tracking_base_url: str = os.environ.get("TRACKING_BASE_URL", "http://localhost:8443")
        self.secret_key: str = os.environ.get("SECRET_KEY", "changeme")
        self._db: aiosqlite.Connection | None = None

    async def startup(self) -> None:
        if self.secret_key == "changeme":
            logger.warning(
                "SECRET_KEY is set to the default 'changeme' — operator API "
                "authentication is DISABLED. Set SECRET_KEY before exposing this "
                "service to any network."
            )
        os.makedirs(os.path.dirname(self.db_path) if "/" in self.db_path else ".", exist_ok=True)
        self._db = await get_db(self.db_path)
        await run_migrations(self._db)

    async def shutdown(self) -> None:
        if self._db:
            await self._db.close()

    @property
    def db(self) -> aiosqlite.Connection:
        if not self._db:
            raise RuntimeError("DB not initialized — call startup() first")
        return self._db


@lru_cache
def get_resources() -> AppResources:
    return AppResources()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    res = get_resources()
    await res.startup()
    yield
    await res.shutdown()


async def get_db_conn() -> AsyncGenerator[aiosqlite.Connection, None]:
    yield get_resources().db


async def verify_api_key(api_key: str | None = Security(_api_key_header)) -> str:
    """FastAPI dependency — enforce X-API-Key on operator routes."""
    res = get_resources()
    expected = res.secret_key
    if expected == "changeme":
        return "dev"
    if not api_key or api_key != expected:
        raise HTTPException(status_code=403, detail="Invalid or missing API key")
    return api_key
