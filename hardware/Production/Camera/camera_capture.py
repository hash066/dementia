from __future__ import annotations

import argparse
import base64
import subprocess
import sys
import tempfile
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
PRODUCTION_DIR = CURRENT_DIR.parent
if str(PRODUCTION_DIR) not in sys.path:
    sys.path.insert(0, str(PRODUCTION_DIR))

from Shared.event_envelope_emitter import EventEnvelopeEmitter


def capture_jpeg(device: str, width: int, height: int, quality: int, timeout_seconds: float) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        out_path = Path(tmp.name)

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "video4linux2",
        "-video_size",
        f"{width}x{height}",
        "-i",
        device,
        "-frames:v",
        "1",
        "-q:v",
        str(quality),
        str(out_path),
    ]
    try:
        subprocess.run(cmd, check=True, timeout=timeout_seconds)
        return out_path.read_bytes()
    finally:
        out_path.unlink(missing_ok=True)


def emit_snapshot(
    emitter: EventEnvelopeEmitter,
    *,
    device: str,
    width: int,
    height: int,
    quality: int,
    location: str,
    trigger: str,
) -> bool:
    jpeg = capture_jpeg(device, width, height, quality, timeout_seconds=8.0)
    keyframe = base64.b64encode(jpeg).decode("ascii")
    payload = {
        "label": "Scene captured",
        "image_base64": keyframe,
        "mime_type": "image/jpeg",
        "location": location,
        "trigger": trigger,
    }
    return emitter.emit("IMAGE", payload, priority="NORMAL")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check the Pi USB camera by saving one photo locally. Nothing is sent to the hub: "
        "only rpi_listener.py sends a photo, and only when it detects a fall."
    )
    parser.add_argument("--out", type=Path, default=Path("camera-check.jpg"), help="Where to save the photo")
    parser.add_argument("--device", default="/dev/video0", help="V4L2 camera device")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--quality", type=int, default=4, help="ffmpeg JPEG q:v value; lower is better")
    args = parser.parse_args()

    try:
        jpeg = capture_jpeg(args.device, args.width, args.height, args.quality, timeout_seconds=8.0)
    except Exception as exc:
        print(f"camera check failed: {exc}", file=sys.stderr)
        return 1
    args.out.write_bytes(jpeg)
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
