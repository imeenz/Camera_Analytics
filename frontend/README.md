# Camera Analytics frontend

Phase 4A dashboard foundation built with React, strict TypeScript, Vite, Tailwind CSS, React Router, Axios, Recharts, and Lucide.

## Start

1. Start the backend from the repository root: `uvicorn src.api.main:app --reload`.
2. In `frontend`, copy `.env.example` to `.env` if the API is not at `http://127.0.0.1:8000/api/v1` and set `VITE_API_BASE_URL`.
3. Run `npm install`, then `npm run dev`.
4. Verify with `npm run typecheck` and `npm run build`.

## Included

- Responsive application shell with navigation, connection status, and a neutral workspace administrator identity.
- Overview KPI cards, occupancy history and daily entry/exit charts, registered camera status list, and recent sessions.
- Typed Axios client and health, videos, cameras, analysis, and results services with abortable reads.
- Reusable analysis WebSocket client with progress event typing, close handling, and bounded exponential reconnection.
- Loading, unavailable, empty, and partial API error states. Metrics only display values returned by API results.

## Endpoint gaps

The backend exposes `/api/v1/health`, `/videos`, `/videos/samples`, `/cameras`, `/analysis`, `/analysis/{session_id}`, `/analysis/{session_id}/results`, `/analysis/{session_id}/outputs`, and `/analysis/{session_id}/ws`. The dashboard aggregates people and occupancy from up to 30 recent sessions whose results are available. Entry/exit cards aggregate completed results from sessions created today, not wall-clock crossing events. There is no cross-session detection time-series endpoint, date-filtered aggregate endpoint, or live camera preview/stream endpoint. Camera connection status is the last stored/tested status, not a live probe. Remaining navigation destinations are foundation placeholders.
## Phase 4B additions

- Profile identity is neutral: Workspace Admin / Local Administrator, with an icon avatar.
- Health state uses `GET /api/v1/health` and refreshes every 10 seconds. The API base defaults to `http://127.0.0.1:8000/api/v1`; the backend CORS defaults allow `http://127.0.0.1:5173` and `http://localhost:5173`.
- Camera management uses the existing list/create/get/update/delete/test routes plus `/cameras/webcams`. RTSP credentials are submitted only in the create/update request, and transient test credentials go in the camera test request body. Password fields clear after submission; responses are sanitized.
- Live monitoring starts and stops actual camera analysis sessions through `/analysis/start` and `/analysis/{session_id}/stop`, and reads progress over `/analysis/{session_id}/ws`. It deliberately shows no video image: the backend does not expose browser-compatible live camera streaming. RTSP cannot be played directly by a browser.

## Current backend limitations

- Camera status is the last stored or tested status; it is not a continuous camera probe.
- Webcam discovery opens local capture devices on the backend host. In the current environment, the webcam discovery request exceeded a 20-second verification timeout, so device discovery could not be confirmed here. The page reports request errors and allows retry; no camera is fabricated.
- A registered RTSP camera with authentication needs credentials again when testing or starting analysis because the backend intentionally does not retain them in clear text.
- The API has no browser-compatible live video stream endpoint. Monitoring cards show camera and processing metadata only, with an explicit unavailable-preview message.


## Phase 4C: video analytics workflow

- The Video Analytics route provides a backend-backed sample/upload library, MP4/AVI validation, upload progress, source metadata, and a local-browser preview for a just-uploaded file. The backend does not serve original input video files, so samples and previously uploaded files show metadata without a fabricated preview.
- Analysis settings map to the actual `AnalysisStartRequest`: model, confidence, frame stride, optional max frames, output switches, supported analytics, normalized counting line, queue/single-zone rectangles, and named multi-zone rectangles. Detection remains enabled as the backend requires. Tracking is enforced when entry/exit or queue analytics need it.
- Processing uses `POST /api/v1/analysis/start`, `/api/v1/analysis/{session_id}/ws`, `/stop`, `/cancel`, and `GET /{session_id}`. The interface reconnects to active sessions from the URL or session history; progress and metrics are only taken from actual backend messages.
- Results use `GET /{session_id}/results`, `/outputs`, and `/export?format=json|csv|occupancy_csv`, plus `/video` and `/heatmap`. Occupancy, queue, entry/exit, and zone charts are drawn only when their returned result or CSV values exist.
- The annotated MP4 is played only when the API reports `browser_compatible_video`; the player uses native pause/seek controls and offers playback speed and fullscreen. A live API check confirmed byte-range seeking (`206 Partial Content`).
- History & reports lists backend sessions and opens active/completed sessions in the analytics workspace using their session ID.

## Phase 4C endpoint limits

The backend has no original uploaded/sample video playback endpoint and no video-delete endpoint. A local object-URL preview is available only during the page lifetime immediately after upload. Sample videos and existing uploaded assets therefore cannot be previewed before analysis through the current API. Annotated output playback and seeking are available when the output exists and the API marks it browser-compatible.

## Phase 4C verification

Against the running FastAPI service, sample listing returned two actual samples. Uploading `store.mp4` returned actual MP4 metadata. A six-frame analysis completed with WebSocket snapshot/progress/completion events and returned results, an annotated browser-compatible MP4, heatmap, JSON summary, metrics CSV, and occupancy CSV. All exports returned HTTP 200; the annotated video range request returned HTTP 206. An unsupported `.txt` upload returned HTTP 400. Temporary upload, session, database records, and generated outputs from this verification were removed afterward.

## Phase 4D: analytics intelligence and reports

- Heatmaps lists recorded sessions and retrieves only the JPEG artifacts reported by `/analysis/{session_id}/outputs`; incomplete or missing artifacts are labeled unavailable. The API returns generated `heatmap.jpg` images, with activity sample count, maximum intensity, and activity flag from the result metadata.
- Occupancy and activity provides session scoped occupancy history, queue timeseries from `metrics_timeseries.csv`, entry/exit result fields, final single-zone counts, and multi-zone counts. Comparisons fetch actual results for individual completed sessions and do not sum results or identify unique people across sessions.
- History & reports adds client side search, source/status filters and date bounds over the most recent 200 session records. Completed rows query output availability, and report detail uses the existing result, outputs, JSON, CSV, occupancy CSV, heatmap and annotated-video endpoints.
- Settings stores the API base URL, refresh interval, density, and supported Video Analytics defaults in browser local storage. It does not store credentials or account information.
- Routes load lazily. The production entry bundle is approximately 246 KB (82.8 KB gzip), compared with the previous 748 KB entry bundle (216.5 KB gzip). Recharts is split into a separate approximately 407 KB (111.5 KB gzip) chunk and is fetched when analytics views load.

### Phase 4D API limits

The backend has no aggregate analytics endpoint, no date query on the session list, and no per-zone spatial coordinate response. Session comparisons therefore retrieve available per-session results in the browser and are limited to the available session history. Heatmaps are JPEG only. Occupancy average is calculated from recorded occupancy change samples and labeled as sampled average; queue summary exposes final size, wait and completed count, while queue size over time comes from the CSV. PDF export is not provided.
