"""Basira API application. Run:  uvicorn app.main:app --port 8000"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    analyses,
    assets,
    auth,
    billing,
    clinics,
    dashboard,
    patients,
    public,
    recalls,
    reports,
    sharing,
    studies,
    users,
)
from app.core.config import get_settings
from app.core.db import init_db


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="Basira API",
        description="AI retinal screening decision support — clinic backend",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api = APIRouter(prefix="/api/v1")
    for router in (
        auth.router,
        clinics.router,
        users.router,
        patients.router,
        studies.router,
        analyses.router,
        reports.router,
        sharing.router,
        recalls.router,
        dashboard.router,
        assets.router,
        billing.router,
    ):
        api.include_router(router)

    @api.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    application.include_router(api)

    # Public share links carry no JWT and must live at a short, phone-friendly path, so
    # they are mounted at the app root rather than under /api/v1. The same router is
    # also exposed under /api/v1 so a deployment that only proxies /api/* (the Next dev
    # server does exactly that) still serves patient links.
    application.include_router(public.router)
    application.include_router(public.router, prefix="/api/v1")
    return application


app = create_app()
