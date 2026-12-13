from ultralytics import YOLO
import cv2
import time
import sys
import os

sys.path.append(
    os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..")
    )
)

from utils.update_metrics import update_queue

# Load model
model = YOLO("yolov8n.pt")

video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error opening video")
    exit()

# Queue Zone
ZONE_X1 = 220
ZONE_Y1 = 120
ZONE_X2 = 500
ZONE_Y2 = 320

# Tracking data
people_in_zone = {}
completed_waits = []

while True:

    ret, frame = cap.read()

    if not ret:
        break

    frame = cv2.resize(frame, (640, 360))

    results = model.track(
        frame,
        persist=True,
        classes=[0],
        conf=0.20,
        tracker="bytetrack.yaml",
        verbose=False
    )

    annotated_frame = results[0].plot()

    current_time = time.time()

    if results[0].boxes.id is not None:

        boxes = results[0].boxes.xyxy.cpu().numpy()
        ids = results[0].boxes.id.cpu().numpy().astype(int)

        current_zone_ids = set()

        for box, track_id in zip(boxes, ids):

            x1, y1, x2, y2 = box

            center_x = int((x1 + x2) / 2)
            center_y = int((y1 + y2) / 2)

            inside_zone = (
                ZONE_X1 <= center_x <= ZONE_X2
                and
                ZONE_Y1 <= center_y <= ZONE_Y2
            )

            if inside_zone:

                current_zone_ids.add(track_id)

                cv2.circle(
                    annotated_frame,
                    (center_x, center_y),
                    6,
                    (0, 255, 0),
                    -1
                )

                if track_id not in people_in_zone:
                    people_in_zone[track_id] = current_time

            else:

                cv2.circle(
                    annotated_frame,
                    (center_x, center_y),
                    6,
                    (0, 0, 255),
                    -1
                )

        leaving_ids = []

        for track_id in people_in_zone:

            if track_id not in current_zone_ids:

                wait_time = current_time - people_in_zone[track_id]

                completed_waits.append(wait_time)

                leaving_ids.append(track_id)

        for track_id in leaving_ids:
            del people_in_zone[track_id]

    current_queue_size = len(people_in_zone)

    if len(completed_waits) > 0:
        avg_wait = sum(completed_waits) / len(completed_waits)
    else:
        avg_wait = 0

    # ==========================
    # UPDATE DASHBOARD CSV
    # ==========================

    update_queue(
    current_queue_size,
    round(avg_wait, 1)
)

    cv2.rectangle(
        annotated_frame,
        (ZONE_X1, ZONE_Y1),
        (ZONE_X2, ZONE_Y2),
        (255, 0, 0),
        3
    )

    cv2.putText(
        annotated_frame,
        f"Queue Size: {current_queue_size}",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 255, 0),
        2
    )

    cv2.putText(
        annotated_frame,
        f"Avg Wait: {avg_wait:.1f}s",
        (20, 80),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 255, 255),
        2
    )

    cv2.imshow("Queue Detection", annotated_frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()