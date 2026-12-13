"""Analysis session lifecycle and WebSocket telemetry router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from ..dependencies import get_analysis_service, get_db, get_ws_manager
from ..schemas.analysis import (
    AnalysisSessionListResponse,
    AnalysisSessionResponse,
    AnalysisStartRequest,
)
from ..services.analysis_service import AnalysisService
from ..ws_manager import WebSocketManager

router = APIRouter(prefix="/api/v1/analysis", tags=["Analysis"])


@router.post(
    "/start",
    response_model=AnalysisSessionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start asynchronous video or live camera analysis",
)
def start_analysis(
    payload: AnalysisStartRequest,
    db: Session = Depends(get_db),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisSessionResponse:
    return analysis_service.start_analysis(db, payload)


@router.get(
    "",
    response_model=AnalysisSessionListResponse,
    summary="List active and historical analysis sessions",
)
def list_analysis_sessions(
    status_filter: str | None = Query(default=None, alias="status"),
    source_type: str | None = Query(default=None),
    camera_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisSessionListResponse:
    return analysis_service.list_sessions(
        db,
        status=status_filter,
        source_type=source_type,
        camera_id=camera_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{session_id}",
    response_model=AnalysisSessionResponse,
    summary="Get analysis session status and progress",
)
def get_analysis_session(
    session_id: str,
    db: Session = Depends(get_db),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisSessionResponse:
    return analysis_service.get_session(db, session_id)


@router.post(
    "/{session_id}/stop",
    response_model=AnalysisSessionResponse,
    summary="Gracefully stop an active analysis session",
)
def stop_analysis_session(
    session_id: str,
    db: Session = Depends(get_db),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisSessionResponse:
    return analysis_service.stop_session(db, session_id)


@router.post(
    "/{session_id}/cancel",
    response_model=AnalysisSessionResponse,
    summary="Cancel a queued or running analysis session",
)
def cancel_analysis_session(
    session_id: str,
    db: Session = Depends(get_db),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisSessionResponse:
    return analysis_service.cancel_session(db, session_id)


@router.websocket("/{session_id}/ws")
async def analysis_progress_websocket(
    websocket: WebSocket,
    session_id: str,
    ws_manager: WebSocketManager = Depends(get_ws_manager),
) -> None:
    """Push throttled progress and analytics updates for an analysis session."""
    app = websocket.app
    analysis_service: AnalysisService = app.state.analysis_service

    with app.state.db_session_factory() as db:
        snapshot = analysis_service.build_ws_snapshot_event(db, session_id)

    if snapshot is None:
        await websocket.close(code=4404, reason="Analysis session not found.")
        return

    await ws_manager.connect(session_id, websocket)
    try:
        await websocket.send_text(snapshot.model_dump_json())
        while True:
            # Keep connection open until client disconnects; ignore incoming pings/text.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(session_id, websocket)
