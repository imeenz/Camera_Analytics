# Camera Analytics Platform - User Guide

This guide describes the workflows currently implemented in the dashboard.

## 1. Introduction and dashboard navigation

Open the frontend in a browser, normally at `http://127.0.0.1:5173/`. The backend must also be running and reachable at the configured API URL.

The sidebar contains:

- **Overview**
- **Live monitoring**
- **Cameras**
- **Video analytics**
- **Occupancy & activity**
- **Heatmaps**
- **History & reports**
- **Settings**

The header shows whether the frontend currently reports a backend connection. If the backend is unavailable, list and analysis pages may show errors or unavailable data.

## 2. Overview dashboard

Overview summarizes:

- Registered camera count and connection labels.
- Available current and recent analysis values.
- People detected across sessions with available structured results.
- Latest occupancy.
- Entries and exits for sessions created today.
- Active queued/running analysis count.
- Camera and session summaries.
- Occupancy history from available session results.

Use **Refresh data** to reload the dashboard. The dashboard health check also refreshes on a preference-controlled interval.

The “Entries today” and “Exits today” values only include data the dashboard can associate with sessions created on the current local date. If no completed result is available, unavailable metrics are shown as blank or unavailable.

## 3. Camera management

Open **Cameras** to:

- View registered webcams and RTSP cameras.
- Add a camera.
- Edit camera name, location, description, transport, RTSP address, or webcam index.
- Delete a camera.
- Test its connection.
- Discover local webcams visible to the backend host.

To register a webcam:

1. Select **Add camera**.
2. Choose **Local webcam**.
3. Enter a name and optional location or description.
4. Enter the backend device index, usually starting at `0`.
5. Register the camera.

To register an RTSP camera:

1. Select **Add camera**.
2. Choose **RTSP camera**.
3. Enter a name and valid `rtsp://` or `rtsps://` address.
4. Enter transient username/password values if required.
5. Select TCP or UDP.
6. Register the camera.

RTSP usernames and passwords are not presented as stored credential fields after submission. The application stores a sanitized host/address and a credential-required flag rather than plaintext credentials.

Use **Test connection** to briefly open the source. The result reports whether the backend received a frame and may update the saved connection status.

Deleting a camera releases preview leases for that camera. Historical analysis session records are preserved; the session relationship is set according to database foreign-key behavior.

## 4. Live camera preview

Open **Live monitoring** to see registered cameras as cards.

For a webcam, select **Connect preview** to create a shared MJPEG preview lease.

For a protected RTSP camera, enter credentials in the preview dialog, then connect. Credentials are sent once and retained only in backend memory for the stream source; they are not included in the stream URL.

Preview cards show:

- Preview or stream state.
- Camera FPS and processing FPS when status is available.
- Occupancy and entry/exit telemetry if live analytics is active.
- Queue and waiting telemetry.
- WebSocket connection state.

Select **Stop preview** to release the stream lease. Browser preview uses `multipart/x-mixed-replace` MJPEG. A preview that cannot open or deliver frames reports an error; use **Retry preview** after resolving the source problem.

Preview is separate from analysis. Closing or navigating away normally causes preview components to release active leases.

## 5. Starting and configuring live analysis

On a camera card in **Live monitoring**:

1. Select **Start analysis**.
2. Review the live analysis configuration.
3. For RTSP sources, enter transient credentials if prompted.
4. Select model and detection settings.
5. Enable or disable analytics.
6. Configure entry/exit line and zone geometry if needed.
7. Select **Start analysis**.

Live sessions require a registered webcam or RTSP camera. Camera preview and live analytics share the capture ownership; the preview system yields capture while analytics is active.

When starting an analysis, the backend creates a queued session and starts a bounded background worker. The card shows progress and live telemetry from the session WebSocket.

Use **Stop gracefully** to request a terminal `stopped` state or **Cancel** to request `cancelled`. A failed source or processing exception produces `failed`.

Live analysis has no finite frame count, so percentage completion is normally unavailable.

## 6. Uploading and selecting videos

Open **Video analytics**. The first stage lists:

- **Sample videos** discovered in `data/videos/`.
- **Uploaded** videos already stored in the backend database and upload directory.

To analyze a sample:

1. Select **Sample videos**.
2. Select a video.
3. Continue to configuration.

To upload a video:

1. Select **Uploaded** or use the upload dropzone.
2. Choose or drop an MP4 or AVI file.
3. Wait for the backend to validate it with OpenCV.
4. Select the uploaded video.

The backend validates:

- File extension.
- Non-zero file size.
- Upload size limit.
- Successful OpenCV metadata read and frame dimensions.

Uploads exceeding `CAMERA_ANALYTICS_MAX_UPLOAD_SIZE_MB`, currently 200 MB by default, are rejected. Invalid or unreadable videos are removed and an error is shown.

Only MP4 and AVI are accepted.

## 7. Configuring video analytics

Continue to **Configure analytics** and set:

- **Detection model:** `yolov8n.pt` or `yolov8s.pt`.
- **Confidence threshold:** range 0.05 to 0.95.
- **Frame stride:** process every Nth frame, from 1 to 30.
- **Maximum frames:** optional positive limit.

Available analytics:

- **Object tracking:** required by entry/exit and queue analytics and can be selected through their enabled state.
- **Entry/exit counting:** counts track crossings over a configured line.
- **Occupancy monitoring:** uses a smoothed count of unique active tracks or detections.
- **Queue analytics:** counts tracked people inside a queue rectangle and estimates wait time.
- **Single-zone analytics:** reports the count in one rectangular normalized zone.
- **Multi-zone analytics:** reports final frame distribution across named rectangles.
- **Heatmap generation:** accumulates spatial person positions.

Zone coordinates are normalized from 0 to 1 and apply to the analyzed frame dimensions. Queue and single zones use foot-point or configured point mode. All rectangles must fit inside the frame.

Generated outputs can include:

- Annotated MP4.
- Heatmap JPEG.
- JSON summary.
- Metrics time-series CSV.
- Occupancy change CSV.

An annotated MP4 or heatmap is only available if processing writes the artifact successfully.

## 8. Understanding processing progress

After starting, the **Processing** stage shows:

- Session ID.
- Session status.
- Processed frames.
- Completion percentage for finite file sources.
- Processing FPS.
- Live occupancy and selected telemetry.
- WebSocket connection state.

Progress for a live webcam or RTSP source normally has no percentage because live streams do not have a finite total frame count.

Terminal statuses are:

- `completed`: processing reached normal end or the maximum frame limit.
- `stopped`: a graceful stop was requested.
- `cancelled`: cancellation was requested.
- `failed`: source opening or processing failed.

Terminal sessions provide the **Open results** action. WebSocket terminal snapshots update the session state and trigger result loading only as needed.

If a session fails or is stopped before expected results are available, the report may show a structured-results unavailable message while artifact links may remain available.

## 9. Occupancy and activity analytics

Open **Occupancy & activity** to select a terminal session and a view:

- **Occupancy analytics**
- **Queue analytics**
- **Zone analytics**

Occupancy uses a median smoothing window of three samples by default. The dashboard reads occupancy change points exported to `occupancy_history.csv`.

Available occupancy fields include:

- Current/latest occupancy.
- Peak occupancy.
- Average sampled occupancy.
- People detected.
- Entry and exit totals.

Queue fields include:

- Average sampled queue size.
- Final queue size.
- Average wait.
- Completed queue count.

Zone fields include:

- Single-zone final count.
- Named multi-zone counts.
- Entry and exit totals.

If an analytics option was disabled or no samples were generated, fields are shown as unavailable or with a blank/no-samples state.

The completed-session comparison chart compares separate sessions. It does not merge or deduplicate people across sessions.

## 10. Heatmaps

Open **Heatmaps** and select a completed session.

A heatmap is available only if the session enabled heatmap generation and export successfully wrote `heatmap.jpg`.

The page shows:

- Generated heatmap image.
- Download link.
- Total activity samples.
- Maximum intensity.
- Whether activity was present.
- Processed frame count.

A run with no detected people may correctly show no activity, zero samples, or a heatmap state with no intensity. This is not evidence that the session failed unless processing or artifact errors are also reported.

## 11. Session history

Open **History & reports** to view session records.

The page provides filters for:

- Text search.
- Source type.
- Status.
- From date.
- To date.

Status badges show queued, running, completed, stopped, cancelled, or failed sessions. Output indicators show when JSON, CSV, heatmap, or annotated-video artifacts are available.

Select a session to open its detailed report.

## 12. Detailed analysis reports

Detailed reports show:

- Source and source reference.
- Status.
- Start time.
- Processed frames.
- Processing FPS.
- Session ID.
- Structured metrics.
- Occupancy and queue charts.
- Zone charts.
- Available exports.
- Heatmap and annotated-video sections when available.

The report displays unavailable metrics rather than inventing values. Missing files are not exposed as successful artifacts.

## 13. Downloading generated outputs

Available output links vary by session:

- **Annotated video:** `GET /api/v1/analysis/{session_id}/video`
- **Heatmap JPEG:** `GET /api/v1/analysis/{session_id}/heatmap`
- **JSON summary:** `GET /api/v1/analysis/{session_id}/export?format=json`
- **Metrics CSV:** `GET /api/v1/analysis/{session_id}/export?format=csv`
- **Occupancy history CSV:** `GET /api/v1/analysis/{session_id}/export?format=occupancy_csv`

For terminal sessions, the outputs endpoint reports which files exist. Browser links may show an artifact even if its browser codec is not confirmed; download availability remains separate from browser playback support.

## 14. Settings and API configuration

Open **Settings** to configure:

- API base URL.
- Dashboard density.
- Health refresh interval.
- Default detection model.
- Default confidence threshold.
- Default frame stride.
- Default annotated-video option.
- Default heatmap option.

The API field should contain the API prefix, for example:

```text
http://127.0.0.1:8000/api/v1
```

Select **Save** to update the browser's local Axios base URL and preferences immediately. Reloading preserves the saved API URL in browser local storage.

If the API URL is changed:

- Confirm the backend is reachable.
- Confirm CORS includes the frontend origin.
- Confirm the frontend is using the saved address shown in Settings.

## 15. Troubleshooting

### Backend says disconnected

- Confirm Uvicorn is running.
- Check `/api/v1/health`.
- Verify the API base URL in Settings.
- Confirm CORS origins include the frontend origin.

### No registered cameras

- Open **Cameras** and register a webcam or RTSP source.
- For webcams, run discovery on the backend host.
- Connection test and preview may fail if a browser or other process already owns the local camera.

### RTSP preview or analysis fails

- Confirm the route is reachable from the backend machine.
- Verify protocol, port, credentials, and TCP/UDP transport.
- Try the **Test connection** action.
- Review server logs for a sanitized connection error.

### No uploaded videos appear

- Use MP4 or AVI.
- Stay under the configured upload-size limit.
- Confirm OpenCV can read the file.
- If an upload file was deleted manually, the metadata record and physical file may no longer be complete.

### No metrics or heatmap

- The analytics option may have been disabled.
- The session may still be running.
- No people may have been detected.
- Processing may have failed or ended before artifacts were exported.
- Check session status and the structured report before concluding that data exists.

### Annotated video cannot play in browser

The dashboard may show the download link even when browser playback is not confirmed. Codec support varies by browser. Download and open the file with a compatible local player if needed.
