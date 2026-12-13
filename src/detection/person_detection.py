from ultralytics import YOLO
import cv2

# Load model
model = YOLO("yolov8n.pt")

video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error opening video")
    exit()

while True:
    ret, frame = cap.read()

    if not ret:
        print("Video ended")
        break

    # Resize frame
    frame = cv2.resize(frame, (900, 500))

    # Detect ONLY people (class 0)
    results = model(
        frame,
        classes=[0],   # person class only
        conf=0.25      # lower confidence for CCTV
    )

    # Fast built-in plotting
    annotated_frame = results[0].plot()

    # Show result
    cv2.imshow("People Detection", annotated_frame)

    # Quit
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()