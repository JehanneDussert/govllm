# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers.benchmark import router as benchmark_router
from routers.config import router as config_router
from routers.eval import router as eval_router
from routers.matrix import router as matrix_router
from routers.arena import router as arena_router
from routers.lifecycle import router as lifecycle_router
from routers.groundtruth import router as groundtruth_router
from routers.identity_access import router as identity_access_router
from shared.config import get_evaluation_settings
from db.database import run_migrations, close_pool
from services.scores import rebuild_cache
from services.judge_config import DEFAULT_JUDGE_MODEL, get_judge_config
from services.judge import JudgeEngine, ModelQuirks, configure_engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
settings = get_evaluation_settings()

DRIFT_CHECK_INTERVAL_SECONDS = 900  # 15 minutes


async def _drift_watcher_loop():
    """Background task: checks production models for score drift every 15 minutes."""
    await asyncio.sleep(60)  # initial delay — let the app warm up
    while True:
        try:
            from services.lifecycle import check_drift

            quarantined = await check_drift()
            if quarantined:
                logger.warning(f"[drift_watcher] Quarantined: {quarantined}")
            else:
                logger.debug("[drift_watcher] No drift detected")
        except Exception as e:
            logger.error(f"[drift_watcher] Error: {e}")
        await asyncio.sleep(DRIFT_CHECK_INTERVAL_SECONDS)


async def _warn_if_judge_drifted() -> None:
    """Make a judge_model saved in Redis that differs from the versioned default
    visible in the logs (e.g. left over by a benchmark run)."""
    try:
        config = await get_judge_config()
    except Exception as exc:  # Redis down must not block startup
        logger.warning(f"[config] could not read judge config at startup: {exc}")
        return
    if config.judge_model != DEFAULT_JUDGE_MODEL:
        logger.warning(
            f"[config] judge_model in use is {config.judge_model!r}, not the versioned "
            f"default {DEFAULT_JUDGE_MODEL!r} — check Settings > Judge"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The judge engine gets its HTTP client and settings here, not at import time.
    # One client for every judge call; the timeout is set per request.
    judge_http = httpx.AsyncClient()
    configure_engine(
        JudgeEngine(
            base_url=settings.litellm_base_url,
            api_key=settings.litellm_api_key,
            client=judge_http,
            quirks=ModelQuirks.from_file(),
        )
    )
    await run_migrations()
    try:
        # Redis is a cache of eval_results: rebuild it so the aggregates never start empty
        await rebuild_cache()
    except Exception as e:
        logger.warning(f"[scores] cache rebuild at startup failed (served from the DB on demand): {e}")
    await _warn_if_judge_drifted()
    drift_task = asyncio.create_task(_drift_watcher_loop())
    yield
    drift_task.cancel()
    try:
        await drift_task
    except asyncio.CancelledError:
        pass
    await close_pool()
    configure_engine(None)
    await judge_http.aclose()


app = FastAPI(
    title="LLM Evaluation",
    description="Judge configurable, scoring souverain, benchmark",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(benchmark_router)
app.include_router(config_router)
app.include_router(eval_router)
app.include_router(matrix_router)
app.include_router(arena_router)
app.include_router(lifecycle_router)
app.include_router(groundtruth_router)
app.include_router(identity_access_router)


@app.get("/health")
async def health():
    return {"service": "evaluation", "status": "ok"}
