"""The camera takes one photo, and only when a fall is detected."""

from __future__ import annotations

import sys
import threading
import types
from pathlib import Path
from typing import Any

import pytest

PRODUCTION_DIR = Path(__file__).resolve().parents[1]


class FakeEmitter:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def emit(self, event_type: str, payload: dict[str, Any], priority: str = "NORMAL", location: str | None = None) -> bool:
        self.events.append((event_type, payload))
        return True


@pytest.fixture
def listener(monkeypatch: pytest.MonkeyPatch) -> Any:
    # pyserial and the generated protobuf module exist only on the Pi.
    pb2 = types.ModuleType("imu_button_pb2")
    pb2.ImuButtonFrame = object  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "imu_button_pb2", pb2)
    monkeypatch.setitem(sys.modules, "serial", types.ModuleType("serial"))
    monkeypatch.syspath_prepend(str(PRODUCTION_DIR))
    monkeypatch.syspath_prepend(str(PRODUCTION_DIR / "CombinedStream"))
    import rpi_listener
    from Camera import camera_capture

    monkeypatch.setattr(camera_capture, "capture_jpeg", lambda *a, **k: b"jpeg")
    return rpi_listener


def _interpreter(listener: Any, emitter: FakeEmitter, capture: bool = True) -> Any:
    return listener.SensorEventInterpreter(emitter, 2.7, 180.0, 8.0, 2.0, "hall", "/dev/video0", capture)


def _frame(accel_g: float = 1.0, button: bool = False) -> Any:
    return types.SimpleNamespace(
        ts_ms=0, button_pressed=button, button_edge=button,
        accel_x=int(accel_g * 16384), accel_y=0, accel_z=0, gyro_x=0, gyro_y=0, gyro_z=0,
    )


def test_fall_takes_exactly_one_photo(listener: Any) -> None:
    emitter = FakeEmitter()
    interpreter = _interpreter(listener, emitter)
    for _ in range(5):
        interpreter.handle_frame(_frame(accel_g=4.0))
    interpreter.finish_photo()
    assert [e[0] for e in emitter.events] == ["FALL", "IMAGE"]
    assert emitter.events[1][1]["trigger"] == "fall"


def test_button_and_normal_movement_take_no_photo(listener: Any) -> None:
    emitter = FakeEmitter()
    interpreter = _interpreter(listener, emitter)
    interpreter.handle_frame(_frame())
    interpreter.handle_frame(_frame(button=True))
    assert [e[0] for e in emitter.events] == ["EMERGENCY"]


def test_photo_can_be_turned_off(listener: Any) -> None:
    emitter = FakeEmitter()
    _interpreter(listener, emitter, capture=False).handle_frame(_frame(accel_g=4.0))
    assert [e[0] for e in emitter.events] == ["FALL"]


def test_camera_check_saves_locally_and_sends_nothing(listener: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from Camera import camera_capture

    monkeypatch.setattr(camera_capture, "emit_snapshot", lambda *a, **k: pytest.fail("sent a photo"))
    out = tmp_path / "check.jpg"
    monkeypatch.setattr(sys, "argv", ["camera_capture.py", "--out", str(out)])
    assert camera_capture.main() == 0
    assert out.read_bytes() == b"jpeg"


def test_button_still_works_while_camera_is_stuck(listener: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from Camera import camera_capture

    release = threading.Event()

    def stuck(*args: Any, **kwargs: Any) -> bytes:
        release.wait(timeout=5)
        return b"jpeg"

    monkeypatch.setattr(camera_capture, "capture_jpeg", stuck)
    emitter = FakeEmitter()
    interpreter = _interpreter(listener, emitter)
    interpreter.handle_frame(_frame(accel_g=4.0))
    interpreter.handle_frame(_frame(button=True))
    seen_while_stuck = [e[0] for e in emitter.events]
    release.set()
    interpreter.finish_photo()
    assert seen_while_stuck == ["FALL", "EMERGENCY"]
    assert [e[0] for e in emitter.events] == ["FALL", "EMERGENCY", "IMAGE"]
