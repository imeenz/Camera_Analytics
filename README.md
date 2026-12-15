# Camera Analytics Platform

Camera Analytics Platform is a local, full-stack application for monitoring camera feeds and analyzing people in live or recorded video. It combines a FastAPI backend, computer vision pipeline, SQLite persistence, WebSocket progress updates, and a React dashboard.

## Problem It Solves

The platform provides a practical way to observe activity from local webcams, RTSP cameras, uploaded MP4/AVI files, and included sample videos. It can detect people, track them across frames, measure occupancy and crossings, analyze configured zones, estimate queue activity, and export final session evidence.

It is intended for local demonstrations and operational analysis, not as a claim of guaranteed real-world accuracy. Detection quality depends on camera placement, lighting, model choice, confidence threshold, occlusion, and movement.

## Key Capabilities

### Live camera monitoring

- Register local webcams and RTSP cameras.
- Discover webcams available to the backend host.
- Test camera connectivity.
- Open browser-compatible MJPEG preview streams.
- Release preview leases cleanly.
- Start live person analytics from the monitoring dashboard.
- Receive live frame, occupancy, entry/exit, queue, zone, and WebSocket telemetry.

### Video analytics

- Upload MP4 or AVI files.
- Analyze MP4/AVI files already stored in `data/videos/`.
- Select a YOLO model, confidence threshold, and frame stride.
- Optionally limit processing to a maximum number of frames.
- Enable or disable tracking, occupancy, entry/exit, queue, single-zone, multi-zone, and heatmap analytics.
- Configure normalized counting lines and rectangular analytics zones.
- Monitor progress while processing is queued or running.
- Stop or cancel active sessions.

### Dashboard and reporting

- Overview statistics and recent-session summaries.
- Occupancy history charts.
- Entry/exit charts.
- Queue, zone, and multi-zone metrics.
- Generated activity heatmap images.
- Session history filters.
- Detailed session reports.
- JSON, metrics CSV, occupancy CSV, heatmap JPEG, and annotated MP4 downloads or links where available.

## Supported Sources

| Source | Requirements | Notes |
|---|---|---|
| Local webcam | Webcam visible to the backend host | Windows uses OpenCV DirectShow capture when available |
| RTSP/RTSPS camera | Reachable network stream | TCP or UDP transport can be selected; credentials are transient for test, preview, and analysis requests |
| Uploaded video | MP4 or AVI, up to the configured upload limit | Uploaded files are validated with OpenCV before metadata is stored |
| Sample video | MP4 or AVI in `data/videos/` | Automatically discovered and listed by the backend |

## Technology Stack

- **Backend:** Python, FastAPI, Uvicorn
- **Computer vision:** OpenCV, Ultralytics YOLO, ByteTrack
- **Persistence:** SQLAlchemy 2, SQLite, Alembic
- **Real-time updates:** FastAPI WebSockets
- **Frontend:** React 18, TypeScript, Vite
- **Charts:** Recharts
- **HTTP client:** Axios
- **UI:** Custom CSS

## Architecture Overview

The React frontend communicates with the FastAPI API at a configurable base URL. The backend creates bounded background analysis jobs, reads frames through a common source adapter, runs the unified analytics pipeline, persists session status and structured summaries in SQLite, writes artifacts to disk, and broadcasts progress through WebSockets.

```mermaid
flowchart LR
    UI[React dashboard] --> API[FastAPI /api/v1]
    API --> DB[(SQLite)]
    API --> Files[Uploads and generated outputs]
    API --> Sources[Webcam / RTSP / video files]
    Sources --> Pipeline[YOLO + ByteTrack + analytics]
    Pipeline --> DB
    Pipeline --> Files
    Pipeline --> WS[WebSocket progress]
    WS --> UI
```

## Installation and Setup

### Prerequisites

- Python 3.11 or compatible Python environment
- Node.js and npm
- YOLO weights `yolov8n.pt` and `yolov8s.pt` in the repository root
- Optional local webcam or reachable RTSP source

The repository already contains these default model weight files in the project root. Both must exist at `yolov8n.pt` and `yolov8s.pt` for the frontend model options to be usable.

### Backend

From the repository root:

```bash
python -m venv .venv
```

Activate the environment:

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

```bash
# Linux/macOS
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

Copy the environment example if local overrides are needed:

```bash
copy .env.example .env
```

```bash
# Linux/macOS
cp .env.example .env
```

Start the backend:

```bash
python -m uvicorn src.api.main:app --reload --host 127.0.0.1 --port 8000
```

The API creates missing SQLite tables at startup and creates upload/output directories when needed.

The migration environment is in `alembic/` and reads `CAMERA_ANALYTICS_DATABASE_URL` from the same settings system as the application. The FastAPI startup also initializes missing tables with SQLAlchemy `create_all`.

### Frontend

From the repository root:

```bash
cd frontend
npm ci
npm run dev
```

The Vite development server is normally available at `http://127.0.0.1:5173/`.

Set the frontend API URL through **Settings** in the dashboard or through `frontend/.env`:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

The browser setting is stored in local storage and overrides the Vite environment value after it is saved.

Frontend checks:

```bash
cd frontend
npm run typecheck
npm run build
```

## Backend Environment Variables

The backend uses Pydantic Settings with the `CAMERA_ANALYTICS_` prefix. It also reads a `.env` file from the repository root.

| Variable | Default | Purpose |
|---|---|---|
| `CAMERA_ANALYTICS_ENVIRONMENT` | `development` | Runtime environment label |
| `CAMERA_ANALYTICS_HOST` | `127.0.0.1` | Intended Uvicorn host |
| `CAMERA_ANALYTICS_PORT` | `8000` | Intended Uvicorn port |
| `CAMERA_ANALYTICS_LOG_LEVEL` | `INFO` | Python log level |
| `CAMERA_ANALYTICS_CORS_ORIGINS` | Localhost/127.0.0.1 Vite origins | Allowed CORS origins |
| `CAMERA_ANALYTICS_DATABASE_URL` | `sqlite:///./data/camera_analytics.db` | SQLAlchemy database URL |
| `CAMERA_ANALYTICS_MAX_UPLOAD_SIZE_MB` | `200` | Maximum accepted video upload size |
| `CAMERA_ANALYTICS_MAX_CONCURRENT_SESSIONS` | `2` | Worker pool size |
| `CAMERA_ANALYTICS_WS_BROADCAST_INTERVAL_SEC` | `0.5` | Configured broadcast setting; the worker also publishes terminal snapshots |
| `CAMERA_ANALYTICS_DEFAULT_MODEL` | `yolov8n.pt` | Default model name |

The frontend-only variable is `VITE_API_BASE_URL`.

## API Documentation

With the backend running:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

Important route groups are:

| Group | Base path |
|---|---|
| Health | `/api/v1/health` |
| Cameras and previews | `/api/v1/cameras` |
| Videos and uploads | `/api/v1/videos` |
| Analysis sessions | `/api/v1/analysis` |
| Structured results and exports | `/api/v1/analysis/{session_id}/...` |

Session progress is available as:

```text
WS /api/v1/analysis/{session_id}/ws
```

The WebSocket message includes session status, processed frame count, processing FPS, occupancy, entries, exits, queue size, wait time, zone counts, and terminal status.

## Project Directory Structure

```text
camera-analytics/
├── src/
│   ├── analytics/         # Occupancy, queue, zone, multi-zone, heatmap analytics
│   ├── api/
│   │   ├── routers/       # Health, camera, video, analysis, and result routes
│   │   ├── schemas/       # Pydantic request/response models
│   │   └── services/      # Backend orchestration and persistence integration
│   ├── core/              # Pipeline, session manager, exporter, model and data models
│   ├── database/          # SQLAlchemy engine, models, repositories
│   ├── detection/         # YOLO person detection
│   ├── sources/           # Webcam, RTSP, and file-source adapters
│   └── tracking/          # ByteTrack and entry/exit tracking
├── frontend/src/
│   ├── api/               # Axios client and API wrappers
│   ├── components/        # Dashboard and analytics components
│   ├── hooks/             # Shared dashboard data loading
│   ├── pages/             # Application routes
│   ├── services/          # WebSocket and result caching
│   └── types/             # Shared frontend data types
├── data/
│   ├── videos/            # Sample videos
│   ├── uploads/           # Uploaded videos
│   └── outputs/           # Session artifacts
├── alembic/               # Database migrations
├── tests/                 # Backend pytest suite
└── docs/                  # User and architecture documentation
```

## Testing

Backend:

```bash
python -m pytest
```

Frontend:

```bash
cd frontend
npm run typecheck
npm run build
```

## Known Limitations

- The application is a local/single-process dashboard; it does not implement authentication or multi-tenant authorization.
- SQLite is the default and migration support is primarily for local deployments.
- Camera credentials are transient and are not intentionally stored as plaintext camera configuration.
- RTSP and webcam availability depends on what the backend host can reach or discover.
- Live source progress does not have a finite total frame count.
- Metric accuracy depends on YOLO confidence, tracking, frame stride, camera angle, occlusion, and configured geometry.
- Detection does not guarantee that people can be identified or counted under every condition.
- Annotated video browser playback depends on the codec generated by the backend and browser support.
- Session comparisons are separate session totals and must not be interpreted as unique people across sessions.
- The dashboard does not currently provide server-side pagination for every result view.
- Some source and output availability depends on successful OpenCV capture and final export.

## Future Improvements

The repository currently does not implement the following, and they should not be assumed:

- Authentication and role-based access control.
- Multi-user or organization isolation.
- A distributed job queue or multiple backend instances.
- Cloud/object storage for uploads and artifacts.
- A production database configuration by default.
- Hardware-accelerated deployment configuration.
- Persistent browser notifications or alert rules.
- A spatial zone editor that draws directly over camera footage.
- Guaranteed annotated-video codec support across all browsers.

For normal usage, see [the user guide](docs/USER_GUIDE.md). For implementation details, see [the architecture guide](docs/ARCHITECTURE.md).
