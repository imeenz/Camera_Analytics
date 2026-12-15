"""FastAPI application factory and entry point (`uvicorn src.api.main:app --reload`)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..database.connection import create_db_engine, create_session_factory, init_db
from ..utils.logging_config import get_logger
from .config import APISettings, get_api_settings
from .exceptions import register_exception_handlers
from .routers import analysis, cameras, health, results, videos
from .services.analysis_service import AnalysisService
from .services.camera_service import CameraService
from .services.camera_stream_service import CameraStreamManager
from .services.result_service import ResultService
from .services.video_service import VideoService
from .ws_manager import WebSocketManager

logger = get_logger(__name__)


def create_app(
    settings: APISettings | None = None,
    *,
    camera_service: CameraService | None = None,
    analysis_service_kwargs: dict | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    cfg = settings or get_api_settings()
    logging.getLogger().setLevel(getattr(logging, cfg.log_level.upper(), logging.INFO))

    engine = create_db_engine(cfg.database_url)
    session_factory = create_session_factory(engine)
    ws_manager = WebSocketManager()

    video_service = VideoService(cfg)
    cam_service = camera_service or CameraService()
    camera_stream_manager = CameraStreamManager()
    res_service = ResultService(cfg)
    ana_kwargs = dict(analysis_service_kwargs or {})
    ana_service = AnalysisService(
        settings=cfg,
        db_session_factory=session_factory,
        video_service=video_service,
        camera_service=cam_service,
        camera_stream_manager=camera_stream_manager,
        ws_manager=ws_manager,
        **ana_kwargs,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        cfg.uploads_dir.mkdir(parents=True, exist_ok=True)
        cfg.outputs_dir.mkdir(parents=True, exist_ok=True)
        init_db(engine)
        ws_manager.set_event_loop(asyncio.get_running_loop())
        logger.info("Camera Analytics API started (env=%s)", cfg.environment)
        try:
            yield
        finally:
            logger.info("Shutting down Camera Analytics API...")
            ana_service.shutdown()
            camera_stream_manager.shutdown()
            engine.dispose()

    application = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description="AI-powered Camera Analytics Platform backend API.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    application.state.settings = cfg
    application.state.engine = engine
    application.state.db_session_factory = session_factory
    application.state.ws_manager = ws_manager
    application.state.video_service = video_service
    application.state.camera_service = cam_service
    application.state.camera_stream_manager = camera_stream_manager
    application.state.analysis_service = ana_service
    application.state.result_service = res_service

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)

    application.include_router(health.router)
    application.include_router(videos.router)
    application.include_router(cameras.router)
    application.include_router(analysis.router)
    application.include_router(results.router)

    return application


app = create_app()
