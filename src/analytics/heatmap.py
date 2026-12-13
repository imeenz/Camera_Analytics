from ultralytics import YOLO
import cv2
import numpy as np

# Load model
model = YOLO("yolov8n.pt")

video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error opening video")
    exit()

FRAME_WIDTH = 640
FRAME_HEIGHT = 360

# Heatmap canvas
heatmap = np.zeros((FRAME_HEIGHT, FRAME_WIDTH), dtype=np.float32)

while True:

    ret, frame = cap.read()

    if not ret:
        break

    frame = cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT))

    results = model.track(
        frame,
        persist=True,
        classes=[0],
        conf=0.20,
        tracker="bytetrack.yaml",
        verbose=False
    )

    annotated_frame = frame.copy()

    if results[0].boxes.id is not None:

        boxes = results[0].boxes.xyxy.cpu().numpy()

        for box in boxes:

            x1, y1, x2, y2 = box

            center_x = int((x1 + x2) / 2)
            center_y = int((y1 + y2) / 2)

            cv2.circle(
                heatmap,
                (center_x, center_y),
                10,
                1,
                -1
            )

    normalized_heatmap = cv2.normalize(
        heatmap,
        None,
        0,
        255,
        cv2.NORM_MINMAX
    )

    normalized_heatmap = normalized_heatmap.astype(np.uint8)

    heatmap_color = cv2.applyColorMap(
        normalized_heatmap,
        cv2.COLORMAP_JET
    )

    overlay = cv2.addWeighted(
    annotated_frame,
    0.5,
    heatmap_color,
    0.5,
    0
)

    # Save latest heatmap for dashboard
    cv2.imwrite(
        "data/analytics/latest_heatmap.jpg",
        overlay
    )

    cv2.imshow("Customer Heatmap", overlay)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()