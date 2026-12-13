from ultralytics import YOLO
import cv2

# Load model
model = YOLO("yolov8s.pt")
video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error opening video")
    exit()

while True:
    ret, frame = cap.read()

    if not ret:
        break

    frame = cv2.resize(frame, (900, 500))

    # Track people
    results = model.track(
    frame,
    persist=True,
    classes=[0],
    conf=0.25
)

    annotated_frame = results[0].plot()

    cv2.imshow("People Tracking", annotated_frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()