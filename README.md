# Farm Pose Stream

A small, container-ready service that turns an IP camera into an annotated YOLOv8 pose-estimation stream.

It was built for farm monitoring: point it at an RTSP/MJPEG camera and it serves a live video feed with detected people and animals drawn on top, plus a single-image inference endpoint. Because inference needs a GPU, it is packaged to run on a RunPod pod or any container host with a CUDA device.

---

## How it works

Two daemon threads run for the lifetime of the process:

```
IP camera ──► capture thread ──► raw_frame ──► inference thread ──► processed_frame
                 (continuous)      (latest)      (YOLOv8-pose)          (latest)
                                                                          │
                              GET /stream  ◄──── MJPEG multipart ─────────┘
                              POST /detect ◄──── single frame, JPEG
```

Both buffers hold only the **latest** frame and are guarded by a single lock. If inference falls behind the camera, older frames are overwritten rather than queued, which keeps latency flat instead of letting the stream drift progressively further behind.

## Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/stream` | Live MJPEG stream (`multipart/x-mixed-replace`) of annotated frames |
| `POST` | `/detect` | Multipart image upload → annotated JPEG response |

Interactive schema at `/docs` while the service runs.

## Quick start

### Docker (recommended for RunPod)

```bash
docker build -t farm-pose-stream .
docker run --rm --gpus all -p 8000:8000 \
  -e CAMERA_SOURCE=http://192.168.1.50:8080/video \
  farm-pose-stream
```

On RunPod, expose HTTP port `8000` and set `CAMERA_SOURCE` to a camera reachable from the pod.

### Local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
CAMERA_SOURCE=http://192.168.1.50:8080/video python main.py
```

Then open <http://localhost:8000/stream> — most browsers render MJPEG directly — or POST an image:

```bash
curl -F file=@frame.jpg http://localhost:8000/detect -o annotated.jpg
```

## Configuration

| Variable | Default | Description |
|---|---|---|
| `CAMERA_SOURCE` | built-in demo URL | Any OpenCV source: MJPEG URL, RTSP URL, or device index |
| `MODEL_PATH` | `yolov8n-pose.pt` | Ultralytics pose model; the nano weights are vendored in the repo |
| `FRAME_SKIP` | `1` | Process every *n*-th frame; raise it to trade latency for GPU load |
| `PORT` | `8000` | HTTP port |

## Notes and limitations

- **Single camera, single process.** The design assumes one stream per container. Run one container per camera.
- **No authentication.** `/stream` and `/detect` are open — put the service behind a reverse proxy with auth before exposing it publicly.
- **Endpoint is unvalidated.** `POST /detect` decodes whatever it receives; reject non-image uploads at the proxy.
- **Weights are committed.** `yolov8n-pose.pt` (6.8 MB) ships with the repo so a container build does not depend on Ultralytics' download host. Replace it with your own fine-tuned model via `MODEL_PATH`.
- **CPU will be slow.** The nano model runs on CPU, but not at a useful frame rate; a GPU is assumed.

## License

MIT — see [LICENSE](LICENSE).
