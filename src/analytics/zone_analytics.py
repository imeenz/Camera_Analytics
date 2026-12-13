from ultralytics import YOLO
import cv2

# Load model
model = YOLO("yolov8n.pt")

video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error opening video")
    exit()

# ==========================
# Zone Coordinates
# ==========================

ZONE_X1 = 220
ZONE_Y1 = 120

ZONE_X2 = 500
ZONE_Y2 = 320

while True:

    ret, frame = cap.read()

    if not ret:
        break

    # Resize for performance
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

    people_in_zone = 0

    if results[0].boxes.id is not None:

        boxes = results[0].boxes.xyxy.cpu().numpy()

        for box in boxes:

            x1, y1, x2, y2 = box

            center_x = int((x1 + x2) / 2)
            center_y = int((y1 + y2) / 2)

            # Default: red = outside zone
            dot_color = (0, 0, 255)

            # Check if person is inside zone
            if (
                ZONE_X1 <= center_x <= ZONE_X2
                and
                ZONE_Y1 <= center_y <= ZONE_Y2
            ):
                people_in_zone += 1

                # Green = inside zone
                dot_color = (0, 255, 0)

            # Draw center point
            cv2.circle(
                annotated_frame,
                (center_x, center_y),
                6,
                dot_color,
                -1
            )

    # Draw zone rectangle
    cv2.rectangle(
        annotated_frame,
        (ZONE_X1, ZONE_Y1),
        (ZONE_X2, ZONE_Y2),
        (255, 0, 0),
        3
    )

    # Zone title
    cv2.putText(
        annotated_frame,
        "Checkout Zone",
        (ZONE_X1, ZONE_Y1 - 10),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (255, 0, 0),
        2
    )

    # Counter
    cv2.putText(
        annotated_frame,
        f"People In Zone: {people_in_zone}",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (0, 255, 0),
        2
    )

    cv2.imshow("Zone Analytics", annotated_frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()