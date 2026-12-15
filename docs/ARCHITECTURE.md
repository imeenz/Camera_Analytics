# Camera Analytics Platform - Architecture

This document describes the implementation present in the repository.

## 1. Overall architecture

The application is a local full-stack system:

- React 18 and TypeScript provide the browser dashboard.
- FastAPI exposes versioned HTTP and WebSocket endpoints.
- OpenCV and Ultralytics YOLO process video frames.
- ByteTrack maintains session-isolated people tracking.
- SQLite stores camera, video, session, and structured result records.
- Session output directories store JSON, CSV, heatmap, and optional annotated video artifacts.

```mermaid
flowchart TB
    subgraph Frontend
        Routes[Lazy-loaded React routes]
        Dashboard[Overview and shared health data]
        Live[Live monitoring]
        Video[Video analytics]
        Reports[History, reports, heatmaps, intelligence]
        Axios[Axios API client]
        WS[Browser WebSocket client]
    end

    subgraph Backend
        Routers[FastAPI routers]
        Services[Camera, video, analysis, result services]
        Sessions[Processing session manager]
        Pipeline[Analytics pipeline]
        Stream[Camera stream lease manager]
        DB[(SQLite)]
        Artifacts[Session output files]
    end

    Sources[Webcam / RTSP / MP4 / AVI]

    Routes --> Dashboard
    Routes --> Live
    Routes --> Video
    Routes --> Reports
    Dashboard --> Axios
    Live --> Axios
    Live --> WS
    Video --> Axios
    Video --> WS
    Reports --> Axios
    Axios --> Routers
    Routers --> Services
    Services --> Sessions
    Services --> Stream
    Services --> DB
    Services --> Artifacts
    Sources --> Stream
    Sources --> Sessions
    Sessions --> Pipeline
    Pipeline --> Artifacts
    Pipeline --> DB
    Pipeline --> Stream
    Sessions --> WS
```

## 2. Frontend structure

The frontend entry is `frontend/src/main.tsx`. It configures the browser router and lazy-loads route components.

The routes are:

- `/`: Overview dashboard.
- `/monitoring`: Live camera preview and live analysis.
- `/cameras`: Camera registration and management.
- `/analytics`: Uploaded/sample video selection and analysis.
- `/insights`: Occupancy, queue, and zone analytics.
- `/heatmaps`: Completed-session heatmap selection.
- `/history`: Session history and filtering.
- `/history/:sessionId`: Detailed analysis report.
- `/settings`: API and default-preference configuration.

`AppLayout` provides navigation and shared outlet context. `useDashboardData` loads health, cameras, sessions, and terminal result prefetch data for the Overview route. Terminal result and output responses are shared through an in-memory cache to reduce route-to-route repeats.

Reusable areas include:

- `components/analytics/`: configuration, progress, results, and video library.
- `components/dashboard/Dashboard.tsx`: overview visualization.
- `components/layout/AppLayout.tsx`: shell and navigation.
- `api/`: Axios instance and API wrappers.
- `services/analysisSocket.ts`: WebSocket connection and terminal-close behavior.
- `types/`: API and analytics request models.

Charts use Recharts. Route chunks are loaded lazily through `React.lazy` and `Suspense`.

## 3. Frontend data and API behavior

The Axios client reads `camera-analytics.api-base` from local storage, then `VITE_API_BASE_URL`, then defaults to `http://127.0.0.1:8000/api/v1`.

API wrappers provide health, cameras, webcam discovery, preview leases, video uploads, session lifecycle, results, outputs, and export URLs.

Most page requests use Axios `AbortSignal` cleanup where the page owns a refresh or load cycle. Live monitoring uses bounded 3-second session/camera polling and 2.5-second stream-status polling while visible. Timers and WebSockets are closed during route unmount.

## 4. Backend structure

The FastAPI factory is in `src/api/main.py`. At startup it:

1. Loads `APISettings`.
2. Creates the SQLAlchemy engine and session factory.
3. Creates the WebSocket manager.
4. Creates video, camera, stream, result, and analysis services.
5. Creates required upload and output directories.
6. Initializes database tables through SQLAlchemy `create_all`.
7. Registers exception handlers and routers.
8. Installs CORS middleware.
9. Registers application state dependencies.

The shutdown lifecycle shuts down analysis and camera stream services and disposes the database engine.

Backend routers are in `src/api/routers/`:

- `health.py`
- `cameras.py`
- `videos.py`
- `analysis.py`
- `results.py`

Pydantic schemas are in `src/api/schemas/`.

## 5. API organization

All application routes use `/api/v1`.

| Route | Purpose |
|---|---|
| `GET /api/v1/health` | Health, database, model, GPU/CPU, and session capacity status |
| `GET/POST/PATCH/DELETE /api/v1/cameras` | Camera CRUD |
| `POST /api/v1/cameras/{camera_id}/test` | Test a source |
| `GET /api/v1/cameras/webcams` | Discover backend-visible webcams |
| `POST /api/v1/cameras/{camera_id}/streams` | Start a preview lease |
| `GET /api/v1/cameras/streams/{stream_id}` | MJPEG preview |
| `GET /api/v1/cameras/streams/{stream_id}/status` | Preview and analytics telemetry |
| `DELETE /api/v1/cameras/streams/{stream_id}` | Release preview lease |
| `POST /api/v1/videos/upload` | Upload and validate MP4/AVI |
| `GET /api/v1/videos/samples` | List samples under `data/videos/` |
| `GET /api/v1/videos` | List uploaded video metadata |
| `GET /api/v1/videos/{video_id}` | Retrieve video metadata |
| `POST /api/v1/analysis/start` | Start a session |
| `GET /api/v1/analysis` | List and filter sessions |
| `GET /api/v1/analysis/{session_id}` | Retrieve session status |
| `POST /api/v1/analysis/{session_id}/stop` | Graceful stop |
| `POST /api/v1/analysis/{session_id}/cancel` | Cooperative cancellation |
| `WS /api/v1/analysis/{session_id}/ws` | Progress WebSocket |
| `GET /api/v1/analysis/{session_id}/results` | Structured result |
| `GET /api/v1/analysis/{session_id}/outputs` | Artifact availability |
| `GET /api/v1/analysis/{session_id}/video` | Annotated MP4 |
| `GET /api/v1/analysis/{session_id}/heatmap` | Heatmap JPEG |
| `GET /api/v1/analysis/{session_id}/export?format=json|csv|occupancy_csv` | JSON or CSV export |

## 6. Configuration

Backend settings are Pydantic models in `src/api/config.py` and `src/config/settings.py`.

The settings system:

- Uses the `CAMERA_ANALYTICS_` environment prefix.
- Reads `.env` from the repository root.
- Anchors filesystem paths to the repository root.
- Caches settings with `lru_cache`.

Default paths:

- Database: `data/camera_analytics.db`
- Uploads: `data/uploads/`
- Samples: `data/videos/`
- Session outputs: `data/outputs/{session_id}/`

Default processing size is 640x360. Frame stride and maximum frames are per-session settings. Default analytics includes tracking, entry/exit, occupancy, queue, single-zone, multi-zone, and heatmap options.

## 7. Camera source abstraction

All sources implement `src/sources/base.py` with:

- `open()`
- `read()`
- `get_metadata()`
- `is_opened()`
- `release()`
- Frame index and sanitized last-error state

The `source_factory.py` factory creates:

- `FileVideoSource`
- `WebcamVideoSource`
- `RTSPVideoSource`

### Uploaded and sample videos

`FileVideoSource` validates `.mp4` and `.avi`, opens the file with OpenCV, and returns sequential frame packets with source FPS and timestamps derived from frame index/FPS.

Uploads are streamed to disk in 1 MiB chunks, limited to `max_upload_size_mb`, validated, and recorded in `video_assets`. Sample videos are discovered directly from `data/videos/`.

### Local webcams

`WebcamVideoSource` opens the configured device index. On Windows it uses `cv2.CAP_DSHOW`; other platforms use the default OpenCV backend.

Frame timestamps use monotonic elapsed time, while live metadata reports the source FPS and live status.

### RTSP streams

`RTSPVideoSource` validates `rtsp://` or `rtsps://`, uses OpenCV FFmpeg capture, and runs a dedicated reader thread with a bounded drop-oldest queue.

The adapter can reconnect a configured number of times and uses TCP or UDP transport. It tracks dropped frames and reconnect count.

RTSP credentials may be included transiently for testing, preview, or analysis. Persistent camera records store sanitized source values and a credential-required flag, not plaintext credentials.

## 8. MJPEG preview

`CameraStreamManager` owns one capture loop per camera and fans the latest JPEG frame to registered browser leases.

- Each preview viewer receives an opaque stream lease ID.
- The maximum viewer count is 8 per camera.
- Frames are delivered at a maximum of 15 FPS.
- Healthy MJPEG responses remain browser-compatible.
- Lease status is structured and queryable.
- When the last viewer leaves, the capture loop stops.
- Preview capture yields to active live analysis.
- Live analysis can publish its existing annotated frame back to preview viewers.

The preview route uses `StreamingResponse` with `multipart/x-mixed-replace`.

## 9. Analytics pipeline

`src/core/pipeline.py` defines `AnalyticsPipeline`, a single-pass pipeline that can process each frame once while sharing tracking and detection data across enabled analytics.

For each frame it:

1. Resizes to the configured processing size while preserving aspect ratio.
2. Runs YOLO person detection.
3. Runs session-isolated ByteTrack tracking if enabled.
4. Updates entry/exit analytics.
5. Updates occupancy.
6. Updates queue state.
7. Updates single-zone state.
8. Updates multi-zone state.
9. Updates heatmap state.
10. Optionally renders a combined annotated frame.

The pipeline preserves isolated tracker state for each processing session and uses a process-wide thread-safe model cache.

## 10. Detection and tracking

`PersonDetector` filters YOLO class `0` as people and applies the configured confidence threshold and optional image size.

`ModelManager` caches loaded weights by resolved weight path and device. It supports `yolov8n.pt` and `yolov8s.pt`.

`PeopleTracker` uses Ultralytics BYTETracker configuration and creates a session-private track-ID class to prevent concurrent sessions from sharing track IDs.

Tracking is enabled automatically when entry/exit or queue analytics require it.

## 11. Occupancy and entry/exit analytics

Occupancy uses:

- Unique track IDs when tracking is active.
- Raw detection count when tracking is not active.
- A median smoothing window, default length three.
- Change detection to create occupancy history points.

Entry/exit uses a configured directed line and track center points. It:

- Computes signed perpendicular distance from the line.
- Applies hysteresis.
- Preserves side state inside the deadband.
- Counts `-1 -> +1` as entered and `+1 -> -1` as exited for vertical-direction semantics.
- Prunes stale track history.

Line coordinates can be normalized and applied to the actual frame dimensions.

## 12. Queue and zone analytics

Queue analytics:

- Uses tracked foot or center points according to zone point mode.
- Records entry and last-seen timestamps.
- Applies an occlusion grace period.
- Evicts stale members and records bounded completed wait times.
- Reports current queue size and average completed wait.

Single-zone analytics counts tracked people or detections whose reference point is inside the configured rectangle or polygon.

Multi-zone analytics counts people across named zones. Overlap is disabled by default, so a person is assigned to the first matching zone in each session's zone order.

## 13. Heatmap generation

`HeatmapGenerator` maintains a float accumulator with frame dimensions. It:

- Adds circular intensity at each person reference point.
- Uses Gaussian smoothing.
- Normalizes intensity.
- Applies a JET color map.
- Blends the map over the source frame.
- Records total samples and maximum intensity.

The final session heatmap is rendered in `SessionExporter` and written to `heatmap.jpg` when heatmap output is enabled.

No heatmap samples may be recorded if no people are detected. A correct zero-activity heatmap metric is not an export failure.

## 14. Session management

`ProcessingSessionManager` creates isolated sessions around:

- A unified video source.
- An analytics configuration.
- A processing configuration.
- An output directory.
- A stop/cancel event pair.
- Session-scoped pipeline state.

`AnalysisService` creates persistent sessions and submits worker functions to a `ThreadPoolExecutor`. Worker concurrency is bounded by `CAMERA_ANALYTICS_MAX_CONCURRENT_SESSIONS`.

Session statuses are:

- `queued`
- `running`
- `completed`
- `stopped`
- `cancelled`
- `failed`

For live sources, progress percentage is `null`. For finite files, it is calculated from frames read relative to source frame count.

Session worker execution updates SQLite progress, persists final structured results, and publishes WebSocket snapshots.

## 15. Database structure

The default database is SQLite and uses WAL mode for SQLite connections. Foreign keys are enabled.

The SQLAlchemy tables are:

| Table | Purpose |
|---|---|
| `video_assets` | Uploaded video metadata |
| `cameras` | Camera metadata, source state, and config |
| `analysis_sessions` | Session status, source, progress, and analytics config |
| `analysis_results` | Structured final summary linked one-to-one to a session |

The initial Alembic revision is `0001_initial_schema`.

The application calls `Base.metadata.create_all` during startup in addition to providing Alembic migration support.

`CameraRepository`, `VideoAssetRepository`, and `AnalysisSessionRepository` encapsulate SQLAlchemy operations. SQLite relationships preserve historical sessions when a camera is deleted by setting the session camera foreign key to `NULL`, subject to database foreign-key behavior.

## 16. WebSocket communication

The analysis WebSocket endpoint:

1. Resolves the session.
2. Builds an initial status snapshot.
3. Registers the browser socket in `WebSocketManager`.
4. Sends the snapshot immediately.
5. Keeps the connection open for worker broadcasts.

Workers publish through `publish_from_thread`, which schedules coroutine broadcasts on the FastAPI event loop. Only sessions with active subscribers are broadcast.

The browser treats `completed`, `cancelled`, `stopped`, or `failed` events as terminal and closes the socket after receiving the snapshot/event.

Terminal snapshots include status and metrics; separate result and output endpoints remain the source of final structured data and artifact availability.

## 17. Export generation

`SessionExporter` collects lightweight frame metrics and writes final artifacts.

It can produce:

- `annotated.mp4`
- `heatmap.jpg`
- `metrics_timeseries.csv`
- `occupancy_history.csv`
- `summary.json`

The timeseries CSV contains frame index, timestamp, detections, tracks, occupancy, entries/exits, queue values, single-zone count, and multi-zone JSON.

The occupancy CSV contains only occupancy change points, not a duplicate row for every frame.

The JSON summary includes session lifecycle fields, source metadata, analytics summaries, output locations, codec metadata, browser-compatibility metadata, and sanitized errors.

The result database stores normalized summary fields and detailed metadata JSON. Occupancy history is read from the CSV artifact at result-request time.

## 18. End-to-end data flow

```mermaid
sequenceDiagram
    participant U as User
    participant F as React frontend
    participant A as FastAPI API
    participant S as Video source
    participant P as CV pipeline
    participant D as SQLite
    participant O as Output directory
    participant W as WebSocket

    U->>F: Select source and configuration
    F->>A: POST /api/v1/analysis/start
    A->>D: Create queued session
    A->>S: Build and open source
    A->>P: Submit bounded worker session
    P->>S: Read frames
    loop Each selected frame
        P->>P: Detect, track, and analyze
        P->>A: Publish frame telemetry
        A->>W: Broadcast progress
        W->>F: Update processing view
    end
    P->>O: Write CSV, JSON, heatmap, optional MP4
    P->>D: Persist terminal status and structured result
    A->>W: Broadcast terminal snapshot
    F->>A: GET results and outputs
    A->>D: Read structured result
    A->>O: Resolve available artifacts
    A->>F: Return report data
```

For live camera analysis, the source is a registered webcam or RTSP camera and the camera stream manager may coordinate capture ownership with browser previews.

For file analysis, the source is resolved from an upload database record or sample catalog entry and read until EOF or the configured frame/stop limit.

## 19. Security and deployment boundaries

The repository is a local application implementation. It does not implement user authentication, session authorization, rate limiting, or organization isolation.

CORS is configured through environment settings. Camera RTSP credentials are excluded from stored camera responses and session URLs.

The API does not claim public-network hardening. Deployments must add authentication, TLS, network restrictions, artifact access controls, and user authorization before exposing the application outside a trusted environment.
