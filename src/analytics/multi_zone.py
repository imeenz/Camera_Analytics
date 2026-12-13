from ultralytics import YOLO
import cv2
import pandas as pd

model = YOLO("yolov8n.pt")

cap = cv2.VideoCapture(
    "data/videos/store.mp4"
)

while True:

    ret, frame = cap.read()

    if not ret:
        break

    frame = cv2.resize(
        frame,
        (640, 360)
    )

    results = model(
        frame,
        classes=[0],
        conf=0.25,
        verbose=False
    )

    entrance = 0
    shopping = 0
    checkout = 0

    for result in results:

        boxes = result.boxes

        for box in boxes:

            x1, y1, x2, y2 = (
                box.xyxy[0]
                .cpu()
                .numpy()
            )

            center_x = int(
                (x1 + x2) / 2
            )

            center_y = int(
                (y1 + y2) / 2
            )

            # Entrance
            if center_x < 200:

                entrance += 1

            # Shopping

            elif center_x < 450:

                shopping += 1

            # Checkout

            else:

                checkout += 1

    pd.DataFrame({

        "entrance": [entrance],
        "shopping": [shopping],
        "checkout": [checkout]

    }).to_csv(

        "data/analytics/zones.csv",
        index=False

    )

    cv2.line(
        frame,
        (200, 0),
        (200, 360),
        (0, 255, 255),
        2
    )

    cv2.line(
        frame,
        (450, 0),
        (450, 360),
        (0, 255, 255),
        2
    )

    cv2.putText(
        frame,
        f"E:{entrance}",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (0,255,0),
        2
    )

    cv2.putText(
        frame,
        f"S:{shopping}",
        (250,40),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (0,255,0),
        2
    )

    cv2.putText(
        frame,
        f"C:{checkout}",
        (500,40),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (0,255,0),
        2
    )

    cv2.imshow(
        "Multi Zone Analytics",
        frame
    )

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()