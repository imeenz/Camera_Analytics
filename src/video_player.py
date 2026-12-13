import cv2
import time

video_path = "data/videos/store.mp4"

cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("Error: Could not open video.")
    exit()

prev_time = 0
frame_count = 0

while True:
    ret, frame = cap.read()

    if not ret:
        print("Video ended.")
        break

    frame_count += 1

    # Resize frame
    frame = cv2.resize(frame, (1000, 600))

    # ---------- Frame Processing ----------

    # 1. Grayscale
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    # 2. Blur
    blurred = cv2.GaussianBlur(gray, (7, 7), 0)

    # 3. Edge detection
    edges = cv2.Canny(blurred, 50, 150)

    # ---------- FPS ----------
    current_time = time.time()
    fps = 1 / (current_time - prev_time) if prev_time != 0 else 0
    prev_time = current_time

    # Overlay text
    cv2.putText(
        frame,
        f"FPS: {int(fps)}",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (0, 255, 0),
        2
    )

    # Show windows
    cv2.imshow("Original Video", frame)
    cv2.imshow("Grayscale", gray)
    cv2.imshow("Blurred", blurred)
    cv2.imshow("Edges", edges)

    # Quit
    if cv2.waitKey(25) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
