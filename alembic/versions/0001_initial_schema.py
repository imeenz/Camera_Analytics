"""Initial schema for cameras, video_assets, analysis_sessions, and analysis_results.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-14 08:35:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "video_assets",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False, unique=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("fps", sa.Float(), nullable=False),
        sa.Column("frame_count", sa.Integer(), nullable=True),
        sa.Column("duration_sec", sa.Float(), nullable=True),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_video_assets_organization_id", "video_assets", ["organization_id"])

    op.create_table(
        "cameras",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location", sa.String(length=128), nullable=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("sanitized_source", sa.String(length=512), nullable=False),
        sa.Column("rtsp_host_url", sa.String(length=512), nullable=True),
        sa.Column("device_index", sa.Integer(), nullable=True),
        sa.Column("transport", sa.String(length=16), nullable=False),
        sa.Column("connection_status", sa.String(length=32), nullable=False),
        sa.Column("enabled_analytics", sa.JSON(), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("organization_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cameras_name", "cameras", ["name"])
    op.create_index("ix_cameras_source_type", "cameras", ["source_type"])
    op.create_index("ix_cameras_organization_id", "cameras", ["organization_id"])

    op.create_table(
        "analysis_sessions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_reference", sa.String(length=512), nullable=False),
        sa.Column(
            "camera_id",
            sa.String(length=64),
            sa.ForeignKey("cameras.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("video_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_frames", sa.Integer(), nullable=False),
        sa.Column("total_frames", sa.Integer(), nullable=True),
        sa.Column("processing_fps", sa.Float(), nullable=False),
        sa.Column("progress_percentage", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("output_directory", sa.String(length=255), nullable=True),
        sa.Column("analytics_config_json", sa.JSON(), nullable=False),
        sa.Column("organization_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analysis_sessions_source_type", "analysis_sessions", ["source_type"])
    op.create_index("ix_analysis_sessions_camera_id", "analysis_sessions", ["camera_id"])
    op.create_index("ix_analysis_sessions_video_id", "analysis_sessions", ["video_id"])
    op.create_index("ix_analysis_sessions_status", "analysis_sessions", ["status"])
    op.create_index("ix_analysis_sessions_organization_id", "analysis_sessions", ["organization_id"])
    op.create_index("ix_analysis_sessions_status_created", "analysis_sessions", ["status", "created_at"])

    op.create_table(
        "analysis_results",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "session_id",
            sa.String(length=64),
            sa.ForeignKey("analysis_sessions.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("total_people_detected", sa.Integer(), nullable=False),
        sa.Column("entries", sa.Integer(), nullable=False),
        sa.Column("exits", sa.Integer(), nullable=False),
        sa.Column("occupancy", sa.Integer(), nullable=False),
        sa.Column("average_queue_size", sa.Float(), nullable=False),
        sa.Column("peak_occupancy", sa.Integer(), nullable=False),
        sa.Column("result_metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analysis_results_session_id", "analysis_results", ["session_id"], unique=True)


def downgrade() -> None:
    op.drop_table("analysis_results")
    op.drop_table("analysis_sessions")
    op.drop_table("cameras")
    op.drop_table("video_assets")
