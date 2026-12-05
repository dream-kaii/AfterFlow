"""存活与就绪探测；本地演示和真实接入状态分开报告。"""
import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.db import base
from app.graph import runtime
from app.kb import milvus_client
from app.tools import registry

router = APIRouter()


@router.get("/healthz")
async def healthz():
    try:
        runtime.get_graph()
        initialized = True
    except RuntimeError:
        initialized = False
    return JSONResponse({"ok": initialized, "mode": settings.mewhelp_mode,
                         "real_model": settings.mewhelp_mode == "live"},
                        status_code=200 if initialized else 503)


@router.get("/readyz")
async def readyz():
    checks = {}
    try:
        async with base.async_session() as session:
            checks["database"] = (await session.execute(text("SELECT 1"))).scalar_one() == 1
    except Exception:
        checks["database"] = False
    try:
        def count():
            client = milvus_client.get_client()
            milvus_client.ensure_collection(client)
            return milvus_client.count(client)
        checks["knowledge"] = await asyncio.wait_for(milvus_client.acall(count), timeout=5) > 0
    except Exception:
        checks["knowledge"] = False
    try:
        specs = await asyncio.wait_for(registry.get_all_specs(), timeout=10)
        names = {spec.name for spec in specs}
        checks["mcp"] = {"query_logistics", "query_warranty", "query_return_status"} <= names
    except Exception:
        checks["mcp"] = False
    try:
        runtime.get_graph()
        checks["graph"] = True
    except RuntimeError:
        checks["graph"] = False
    ready = all(checks.values())
    return JSONResponse({"ok": ready, "mode": settings.mewhelp_mode, "checks": checks,
                         "real_model_verified": False}, status_code=200 if ready else 503)
