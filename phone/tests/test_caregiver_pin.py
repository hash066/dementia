"""Ending an emergency needs the caregiver PIN, and a forgotten PIN can always be reset."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from starlette.testclient import TestClient

from phone import caregiver_pin
from phone.intake.server import app
from phone.memory import upsert
from phone.memory.db import get_db

from conftest import CAREGIVER_PIN


def _raise_alarm() -> None:
    with get_db().write() as conn:
        upsert.set_setting(conn, "active_emergency", "true")


def _ack(client: TestClient, **body: str) -> int:
    return client.post("/query/ack-emergency", json={"event_id": "x", **body}).status_code


def _active(client: TestClient) -> bool:
    return bool(client.get("/query/status").json()["active_emergency"])


@pytest.mark.parametrize("body", [{}, {"pin": ""}, {"pin": "0000"}])
def test_missing_or_wrong_pin_leaves_emergency_active(client: TestClient, body: dict[str, str]) -> None:
    _raise_alarm()
    assert _ack(client, **body) == 403
    assert _active(client)


def test_right_pin_ends_emergency(client: TestClient) -> None:
    _raise_alarm()
    assert _ack(client, pin=CAREGIVER_PIN) == 200
    assert not _active(client)


def test_repeated_wrong_pins_lock_only_for_a_minute(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("phone.caregiver_pin.time.monotonic", lambda: now[0])
    _raise_alarm()
    assert [_ack(client, pin="0000") for _ in range(6)] == [403] * 5 + [429]
    assert _ack(client, pin=CAREGIVER_PIN) == 429
    now[0] += caregiver_pin.LOCK_SECONDS + 1
    assert _ack(client, pin=CAREGIVER_PIN) == 200


def test_forgotten_pin_can_be_reset_while_hub_runs(client: TestClient) -> None:
    assert [_ack(client, pin="0000") for _ in range(6)][-1] == 429
    subprocess.run(
        [sys.executable, "-m", "phone.scripts.caregiver_pin", "--pin", "7351"],
        check=True, env=os.environ.copy(),
    )
    assert _ack(client, pin="7351") == 200  # the reset also lifts the block
    assert _ack(client, pin=CAREGIVER_PIN) == 403


def test_old_wrong_tries_are_forgotten(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("phone.caregiver_pin.time.monotonic", lambda: now[0])
    for n in range(50):
        caregiver_pin.verify("0000", f"10.0.0.{n}")
    now[0] += caregiver_pin.LOCK_SECONDS
    caregiver_pin.verify("0000", "10.0.1.1")
    assert list(caregiver_pin._wrong) == ["10.0.1.1"]


def test_first_start_prints_a_pin_once(tmp_db_path: object, capsys: pytest.CaptureFixture[str]) -> None:
    caregiver_pin.reset_attempts()
    with TestClient(app) as c:
        pin = capsys.readouterr().out.split("emergency: ")[1][:6]
        assert _ack(c, pin=pin) == 200
    with TestClient(app):
        assert "emergency: " not in capsys.readouterr().out


def test_pin_is_not_stored_in_plain_text(client: TestClient) -> None:
    assert CAREGIVER_PIN not in upsert.get_setting(get_db().raw, caregiver_pin.SETTING_KEY)


@pytest.mark.parametrize("bad", ["123", "123456789", "12a4", ""])
def test_bad_pins_are_refused(client: TestClient, bad: str) -> None:
    with pytest.raises(ValueError):
        caregiver_pin.set_pin(bad)


def test_hub_processes_starting_together_share_one_pin(tmp_db_path: object) -> None:
    get_db()
    code = "from phone import caregiver_pin; print(caregiver_pin.create_first_pin() or '')"
    procs = [
        subprocess.Popen([sys.executable, "-c", code], env=os.environ.copy(), stdout=subprocess.PIPE, text=True)
        for _ in range(4)
    ]
    printed = [out for p in procs if (out := p.communicate(timeout=30)[0].strip())]
    assert [p.returncode for p in procs] == [0] * 4
    assert len(printed) == 1
    assert caregiver_pin.verify(printed[0], "test")
