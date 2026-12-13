from ultralytics import YOLO
import cv2
import pandas as pd
from datetime import datetime
import sys
import os

sys.path.append(
    os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..")
    )
)

from utils.update_metrics import update_occupancy

# Load YOLO model
model = YOLO("yolov8n.pt")

video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error opening video")
    exit()

# Used to avoid writing duplicate history rows
last_saved_occupancy = None

while True:

    ret, frame = cap.read()

    if not ret:
        print("Video ended")
        break

    frame = cv2.resize(frame, (900, 500))

    results = model(
        frame,
        classes=[0],
        conf=0.25,
        verbose=False
    )

    people_count = 0

    for result in results:

        boxes = result.boxes

        people_count += len(boxes)

    # Update occupancy.csv
    update_occupancy(
        people_count
    )

    # Save history only when occupancy changes
    if people_count != last_saved_occupancy:

        new_row = pd.DataFrame({
            "timestamp": [
                datetime.now().strftime("%H:%M:%S")
            ],
            "occupancy": [
                people_count
            ]
        })

        new_row.to_csv(
            "data/analytics/occupancy_history.csv",
            mode="a",
            header=False,
            index=False
        )

        last_saved_occupancy = people_count

    print(
        f"Occupancy = {people_count}"
    )

    annotated_frame = results[0].plot()

    # Save latest camera image for dashboard
    cv2.imwrite(
        "data/analytics/live_camera.jpg",
        annotated_frame
    )

    cv2.putText(
        annotated_frame,
        f"Occupancy: {people_count}",
        (20, 50),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (0, 255, 0),
        2
    )

    cv2.imshow(
        "Occupancy Counter",
        annotated_frame
    )

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()