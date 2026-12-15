"""FastAPI dependency providers backed by app.state."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Request, WebSocket
from sqlalchemy.orm import Session

from ..database.connection import get_db_session
from .config import APISettings
from .services.analysis_service import AnalysisService
from .services.camera_service import CameraService
from .services.camera_stream_service import CameraStreamManager
from .services.result_service import ResultService
from .services.video_service import VideoService
from .ws_manager import WebSocketManager


def get_settings(request: Request) -> APISettings:
    return request.app.state.settings


def get_db(request: Request) -> Generator[Session, None, None]:
    yield from get_db_session(request.app.state.db_session_factory)


def get_video_service(request: Request) -> VideoService:
    return request.app.state.video_service


def get_camera_service(request: Request) -> CameraService:
    return request.app.state.camera_service


def get_camera_stream_manager(request: Request) -> CameraStreamManager:
    return request.app.state.camera_stream_manager


def get_analysis_service(request: Request) -> AnalysisService:
    return request.app.state.analysis_service


def get_result_service(request: Request) -> ResultService:
    return request.app.state.result_service


def get_ws_manager(websocket: WebSocket) -> WebSocketManager:
    return websocket.app.state.ws_manager
