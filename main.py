from fastapi import FastAPI, File, UploadFile, Response
from fastapi.responses import StreamingResponse
import cv2
import numpy as np
from ultralytics import YOLO
import threading
import time
import os
from contextlib import asynccontextmanager

# Configured through the environment so the same image can be deployed to
# different cameras/pods. See README.md for the full list.
CAMERA_SOURCE = os.getenv('CAMERA_SOURCE', 'http://10.48.85.226:8080/video')
MODEL_PATH = os.getenv('MODEL_PATH', 'yolov8n-pose.pt')
FRAME_SKIP = int(os.getenv('FRAME_SKIP', '1'))

raw_frame = None
processed_frame = None
lock = threading.Lock()
running = True

model = YOLO(MODEL_PATH)

def capture_frames():
    global raw_frame, running
    cap = cv2.VideoCapture(CAMERA_SOURCE)
    while running:
        success, frame = cap.read()
        if success:
            with lock:
                raw_frame = frame
        else:
            time.sleep(0.01)
    cap.release()

def process_frames():
    global raw_frame, processed_frame, running
    frame_count = 0
    while running:
        if raw_frame is None:
            time.sleep(0.01)
            continue

        with lock:
            frame = raw_frame.copy()

        frame_count += 1
        if frame_count % FRAME_SKIP != 0:
            with lock:
                processed_frame = frame
            continue

        # Run YOLOv8 Pose inference
        results = model(frame, verbose=False)
        annotated = results[0].plot()

        with lock:
            processed_frame = annotated

        time.sleep(0.01)  # optional CPU relief

def generate_stream():
    while running:
        if processed_frame is None:
            time.sleep(0.01)
            continue

        with lock:
            frame = processed_frame.copy()

        ret, buffer = cv2.imencode('.jpg', frame)
        if not ret:
            continue

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

@asynccontextmanager
async def lifespan(app: FastAPI):
    global running
    running = True
    threading.Thread(target=capture_frames, daemon=True).start()
    threading.Thread(target=process_frames, daemon=True).start()
    print("FastAPI server started...")
    yield
    # Shutdown
    running = False
    print("FastAPI server shutting down...")


# FastAPI app
app = FastAPI(lifespan=lifespan)

@app.get("/stream")
def stream():
    return StreamingResponse(generate_stream(),
                             media_type="multipart/x-mixed-replace;boundary=frame")

@app.post("/detect")
async def detect(file: UploadFile = File(...)):
    contents = await file.read()
    nparr = np.frombuffer(contents, np.uint8)
    frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    results = model(frame, verbose=False)
    annotated_frame = results[0].plot()

    ret, buffer = cv2.imencode('.jpg', annotated_frame)
    return Response(content=buffer.tobytes(), media_type="image/jpeg")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv('PORT', '8000')))
