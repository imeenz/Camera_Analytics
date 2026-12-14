"""Results, artifact listing, video/heatmap streaming, and export router."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..dependencies import get_db, get_result_service
from ..schemas.analysis import AnalysisOutputsResponse, AnalysisResultResponse
from ..services.result_service import ResultService

router = APIRouter(prefix="/api/v1/analysis", tags=["Results"])


@router.get(
    "/{session_id}/results",
    response_model=AnalysisResultResponse,
    summary="Retrieve structured analytics summary and occupancy history",
)
def get_analysis_results(
    session_id: str,
    db: Session = Depends(get_db),
    result_service: ResultService = Depends(get_result_service),
) -> AnalysisResultResponse:
    return result_service.get_results(db, session_id)


@router.get(
    "/{session_id}/outputs",
    response_model=AnalysisOutputsResponse,
    summary="List available output artifact URLs for a session",
)
def get_analysis_outputs(
    session_id: str,
    db: Session = Depends(get_db),
    result_service: ResultService = Depends(get_result_service),
) -> AnalysisOutputsResponse:
    return result_service.get_outputs(db, session_id)


@router.get(
    "/{session_id}/video",
    summary="Stream or download the annotated output video",
)
def get_annotated_video(
    session_id: str,
    db: Session = Depends(get_db),
    result_service: ResultService = Depends(get_result_service),
) -> FileResponse:
    path = result_service.resolve_artifact(db, session_id, "annotated.mp4")
    return FileResponse(
        path=path,
        media_type="video/mp4",
        filename=f"{session_id}_annotated.mp4",
        content_disposition_type="inline",
    )


@router.get(
    "/{session_id}/heatmap",
    summary="Retrieve the final spatial heatmap image",
)
def get_heatmap_image(
    session_id: str,
    db: Session = Depends(get_db),
    result_service: ResultService = Depends(get_result_service),
) -> FileResponse:
    path = result_service.resolve_artifact(db, session_id, "heatmap.jpg")
    return FileResponse(
        path=path,
        media_type="image/jpeg",
        filename=f"{session_id}_heatmap.jpg",
    )


@router.get(
    "/{session_id}/export",
    summary="Export session analytics as JSON or CSV",
)
def export_analysis_data(
    session_id: str,
    format: Literal["json", "csv", "occupancy_csv"] = Query(default="json"),
    db: Session = Depends(get_db),
    result_service: ResultService = Depends(get_result_service),
) -> FileResponse:
    if format == "json":
        path = result_service.resolve_artifact(db, session_id, "summary.json")
        return FileResponse(path=path, media_type="application/json", filename=f"{session_id}_summary.json")
    if format == "occupancy_csv":
        path = result_service.resolve_artifact(db, session_id, "occupancy_history.csv")
        return FileResponse(path=path, media_type="text/csv", filename=f"{session_id}_occupancy_history.csv")
    path = result_service.resolve_artifact(db, session_id, "metrics_timeseries.csv")
    return FileResponse(path=path, media_type="text/csv", filename=f"{session_id}_timeseries.csv")
