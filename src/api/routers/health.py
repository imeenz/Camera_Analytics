"""Health check router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session
import torch

from ...config.settings import AVAILABLE_MODELS
from ..config import APISettings
from ..dependencies import get_analysis_service, get_db, get_settings
from ..schemas.common import HealthResponse
from ..services.analysis_service import AnalysisService

router = APIRouter(prefix="/api/v1", tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check(
    request: Request,
    db: Session = Depends(get_db),
    settings: APISettings = Depends(get_settings),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> HealthResponse:
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    torch_device = "cuda" if torch.cuda.is_available() else "cpu"
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database_connected=db_ok,
        torch_device=torch_device,
        available_models=list(AVAILABLE_MODELS),
        active_sessions=analysis_service.active_session_count,
        max_concurrent_sessions=settings.max_concurrent_sessions,
    )
