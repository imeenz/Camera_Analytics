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

