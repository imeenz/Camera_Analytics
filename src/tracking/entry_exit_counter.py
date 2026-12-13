from ultralytics import YOLO
import cv2

# Load model
model = YOLO("yolov8n.pt")

video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error opening video")
    exit()

# Counting line position
line_x = 320

# Counters
entered = 0
exited = 0

# Tracking history
track_history = {}
counted_ids = set()

while True:
    ret, frame = cap.read()

    if not ret:
        break

    # Resize for better performance
    frame = cv2.resize(frame, (640, 360))

    # Tracking
    results = model.track(
        frame,
        persist=True,
        classes=[0],
        conf=0.20,
        tracker="bytetrack.yaml",
        verbose=False
    )

    annotated_frame = results[0].plot()

    # Counting logic
    if results[0].boxes.id is not None:

        boxes = results[0].boxes.xyxy.cpu().numpy()
        ids = results[0].boxes.id.cpu().numpy().astype(int)

        for box, track_id in zip(boxes, ids):

            x1, y1, x2, y2 = box

            center_x = int((x1 + x2) / 2)

            # First time seeing this ID
            if track_id not in track_history:
                track_history[track_id] = center_x
                continue

            previous_x = track_history[track_id]

            # Left -> Right
            if (
                previous_x < line_x
                and center_x >= line_x
                and track_id not in counted_ids
            ):
                entered += 1
                counted_ids.add(track_id)

            # Right -> Left
            elif (
                previous_x > line_x
                and center_x <= line_x
                and track_id not in counted_ids
            ):
                exited += 1
                counted_ids.add(track_id)

            track_history[track_id] = center_x

    # Draw counting line
    cv2.line(
        annotated_frame,
        (line_x, 0),
        (line_x, 360),
        (0, 255, 255),
        3
    )

    # Display counters
    cv2.putText(
        annotated_frame,
        f"Entered: {entered}",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 255, 0),
        2
    )

    cv2.putText(
        annotated_frame,
        f"Exited: {exited}",
        (20, 80),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 0, 255),
        2
    )

    cv2.imshow("Entry Exit Counter", annotated_frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()