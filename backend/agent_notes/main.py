"""FastAPI application entrypoint.

Run with:  uvicorn agent_notes.main:app --reload
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agents import CoderAgent
from .agents.interactive import InteractiveAgentRegistry
from .api.admin_routes import build_router as build_admin_router
from .api.ai_routes import build_router as build_ai_router
from .api.auth_routes import build_router as build_auth_router
from .api.raw_routes import build_router as build_raw_router
from .auth import make_get_user_ctx
from .config import Settings, load_settings
from .llm import build_provider
from .notes import NoteStore
from .scheduler import MaintenanceScheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s | %(message)s")
log = logging.getLogger("agent_notes")


class AppState:
    def __init__(self, settings: Settings):
        settings.ensure_dirs()
        self.settings = settings
        self.store = NoteStore(
            db_path=settings.db_path,
            files_dir=settings.files_dir,
        )
        self.provider = build_provider(settings)
        self.coder = CoderAgent(settings.data_dir / "generated_tools")
        self.registry = InteractiveAgentRegistry(
            provider=self.provider,
            store=self.store,
            coder=self.coder,
            memory_dir=settings.memory_dir,
        )
        self.scheduler = MaintenanceScheduler(self.store, settings.maintain_interval)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    state = AppState(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        state.scheduler.start()
        log.info("agent_notes started (llm=%s, model=%s)", settings.llm_provider, settings.llm_model)
        try:
            yield
        finally:
            await state.scheduler.stop()

    app = FastAPI(title="agent_notes", version="0.1.0", lifespan=lifespan)
    app.state.state = state

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    get_user_ctx = make_get_user_ctx(
        store_getter=lambda: state.store,
        settings_getter=lambda: state.settings,
    )

    app.include_router(build_auth_router(
        store_getter=lambda: state.store,
        settings_getter=lambda: state.settings,
        get_user_ctx=get_user_ctx,
    ))
    app.include_router(build_raw_router(
        store_getter=lambda: state.store,
        get_user_ctx=get_user_ctx,
    ))
    app.include_router(build_admin_router(
        store_getter=lambda: state.store,
        get_user_ctx=get_user_ctx,
    ))
    app.include_router(build_ai_router(
        registry_getter=lambda: state.registry,
        store_getter=lambda: state.store,
        get_user_ctx=get_user_ctx,
    ))

    @app.get("/api/health")
    def health():
        return {"ok": True, "llm_provider": settings.llm_provider}

    return app


app = create_app()
