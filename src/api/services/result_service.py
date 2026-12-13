"""Business logic for safe retrieval of analysis results and session artifacts."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ...database.repositories import AnalysisSessionRepository
from ..config import APISettings
from ..exceptions import ConflictError, NotFoundError, ValidationAppError
from ..schemas.analysis import AnalysisOutputsResponse, AnalysisResultResponse

_INCOMPLETE_STATUSES = frozenset({"queued", "running"})


class ResultService:
    """Reads persisted analysis results and safely serves session artifacts."""

    def __init__(self, settings: APISettings) -> None:
        self.settings = settings

    def _session_dir(self, session_id: str) -> Path:
        root = self.settings.outputs_dir.resolve()
        candidate = (root / session_id).resolve()
        if not candidate.is_relative_to(root):
            raise ValidationAppError("Invalid session identifier.")
        return candidate

    def _read_summary_json(self, session_dir: Path) -> dict[str, Any]:
        summary_path = session_dir / "summary.json"
        if not summary_path.exists():
            return {}
        try:
            return json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _read_occupancy_history(self, session_dir: Path) -> list[dict[str, Any]]:
        csv_path = session_dir / "occupancy_history.csv"
        if not csv_path.exists():
            return []
        rows: list[dict[str, Any]] = []
        with csv_path.open("r", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                rows.append(
                    {
                        "timestamp": row.get("timestamp"),
                        "video_time_sec": float(row["video_time_sec"]) if row.get("video_time_sec") else 0.0,
                        "occupancy": int(row["occupancy"]) if row.get("occupancy") else 0,
                    }
                )
        return rows

    def get_outputs(self, db: Session, session_id: str) -> AnalysisOutputsResponse:
        session = AnalysisSessionRepository(db).get(session_id)
        if session is None:
            raise NotFoundError(f"Analysis session '{session_id}' not found.")
        if session.status in _INCOMPLETE_STATUSES:
            raise ConflictError(
                f"Analysis session '{session_id}' is currently '{session.status}'; outputs are not ready yet."
            )

        session_dir = self._session_dir(session_id)
        has_video = (session_dir / "annotated.mp4").exists()
        has_heatmap = (session_dir / "heatmap.jpg").exists()
        has_summary = (session_dir / "summary.json").exists()
        has_ts_csv = (session_dir / "metrics_timeseries.csv").exists()
        has_occ_csv = (session_dir / "occupancy_history.csv").exists()

        summary = self._read_summary_json(session_dir)
        out_meta = summary.get("outputs") or {}

        return AnalysisOutputsResponse(
            session_id=session.id,
            status=session.status,
            has_annotated_video=has_video,
            has_heatmap=has_heatmap,
            has_summary_json=has_summary,
            has_timeseries_csv=has_ts_csv,
            has_occupancy_csv=has_occ_csv,
            video_codec=out_meta.get("video_codec"),
            browser_compatible_video=bool(out_meta.get("browser_compatible_video", False)),
            video_url=f"/api/v1/analysis/{session.id}/video" if has_video else None,
            heatmap_url=f"/api/v1/analysis/{session.id}/heatmap" if has_heatmap else None,
            export_json_url=f"/api/v1/analysis/{session.id}/export?format=json" if has_summary else None,
            export_csv_url=f"/api/v1/analysis/{session.id}/export?format=csv" if has_ts_csv else None,
        )

    def get_results(self, db: Session, session_id: str) -> AnalysisResultResponse:
        session = AnalysisSessionRepository(db).get(session_id)
        if session is None:
            raise NotFoundError(f"Analysis session '{session_id}' not found.")
        if session.status in _INCOMPLETE_STATUSES:
            raise ConflictError(
                f"Analysis session '{session_id}' is currently '{session.status}'; results are not ready yet."
            )
        if session.result is None:
            raise NotFoundError(f"No analytics results available for session '{session_id}'.")

        session_dir = self._session_dir(session_id)
        meta = dict(session.result.result_metadata or {})
        outputs = self.get_outputs(db, session_id)
        occ_history = self._read_occupancy_history(session_dir)

        return AnalysisResultResponse(
            session_id=session.id,
            status=session.status,
            total_people_detected=session.result.total_people_detected,
            entries=session.result.entries,
            exits=session.result.exits,
            occupancy=session.result.occupancy,
            average_queue_size=session.result.average_queue_size,
            peak_occupancy=session.result.peak_occupancy,
            occupancy_history=occ_history,
            entry_exit_metrics=dict(meta.get("entry_exit") or {}),
            queue_metrics=dict(meta.get("queue") or {}),
            zone_metrics=dict(meta.get("single_zone") or {}),
            multi_zone_metrics=dict(meta.get("multi_zone") or {}),
            heatmap_metrics=dict(meta.get("heatmap") or {}),
            outputs=outputs,
            created_at=session.result.created_at,
        )

    def resolve_artifact(
        self,
        db: Session,
        session_id: str,
        filename: str,
    ) -> Path:
        """Safely locate an artifact file inside outputs_dir/<session_id>."""
        session = AnalysisSessionRepository(db).get(session_id)
        if session is None:
            raise NotFoundError(f"Analysis session '{session_id}' not found.")
        if session.status in _INCOMPLETE_STATUSES:
            raise ConflictError(
                f"Analysis session '{session_id}' is currently '{session.status}'; artifacts are not finalized."
            )

        session_dir = self._session_dir(session_id)
        target = (session_dir / filename).resolve()
        if not target.is_relative_to(session_dir):
            raise ValidationAppError("Invalid artifact path.")
        if not target.exists() or not target.is_file():
            raise NotFoundError(f"Artifact '{filename}' not found for session '{session_id}'.")
        return target
