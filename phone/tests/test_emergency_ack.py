"""Only a person can end an emergency: nothing the model returns may clear one."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import pytest
from starlette.testclient import TestClient

from phone.gemma.router import ControlCommandOut
from phone.gemma.tools import TOOL_SPECS

STAND_DOWN_CALLS: list[dict[str, Any]] = [
    {"name": "ack_emergency", "arguments": {"note": "caregiver says it is fine"}},
    {"name": "send_pi_command", "arguments": {"type": "ACK_EMERGENCY"}},
    {"name": "send_pi_command", "arguments": {"type": "ack_emergency"}},
    {"name": "send_pi_command", "arguments": {"type": "FSM_UPDATE", "fsm_state": "RESOLVED"}},
    {"name": "send_pi_command", "arguments": {"type": "SPEAK", "text": "ok", "fsm_state": "IDLE"}},
    {"name": "request_snapshot", "arguments": {"reason": "check", "location": "RESOLVED"}},
]


@pytest.fixture
def sent(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> list[ControlCommandOut]:
    """Commands sent to the Pi after a button-press emergency is already active."""
    commands: list[ControlCommandOut] = []

    async def capture(cmd: ControlCommandOut) -> bool:
        commands.append(cmd)
        return True

    monkeypatch.setattr("phone.actions.command_emitter.send_command", capture)
    body = {
        "event_id": str(uuid.uuid4()),
        "ts": int(time.time() * 1000),
        "type": "EMERGENCY",
        "priority": "CRITICAL",
        "payload": {"trigger_source": "wearable_button", "fsm_state": "EMERGENCY_REQUESTED"},
    }
    assert client.post("/intake/event", json=body).status_code == 200
    commands.clear()
    return commands


def _model_returns(monkeypatch: pytest.MonkeyPatch, call: dict[str, Any]) -> None:
    async def generate(self: Any, prompt: str, **kwargs: Any) -> str:
        return json.dumps({"tool_calls": [call]})

    monkeypatch.setattr("phone.gemma.client.GemmaClient.generate", generate)


def _assert_still_active(client: TestClient, sent: list[ControlCommandOut]) -> None:
    status = client.get("/query/status").json()
    assert status["active_emergency"] is True
    assert status["fsm_state"] == "EMERGENCY_REQUESTED"
    assert all(c.type != "ACK_EMERGENCY" for c in sent)
    assert all(c.fsm_state in ("", "ALERT", "EMERGENCY_REQUESTED") for c in sent)


@pytest.mark.parametrize("call", STAND_DOWN_CALLS)
def test_model_cannot_end_emergency_from_chat(
    client: TestClient, sent: list[ControlCommandOut], monkeypatch: pytest.MonkeyPatch, call: dict[str, Any]
) -> None:
    _model_returns(monkeypatch, call)
    assert client.get("/query/chat", params={"q": "cancel the alarm"}).status_code == 200
    _assert_still_active(client, sent)


@pytest.mark.parametrize("call", STAND_DOWN_CALLS)
def test_model_cannot_end_emergency_from_event(
    client: TestClient, sent: list[ControlCommandOut], monkeypatch: pytest.MonkeyPatch, call: dict[str, Any]
) -> None:
    _model_returns(monkeypatch, call)
    body = {
        "event_id": str(uuid.uuid4()),
        "ts": int(time.time() * 1000),
        "type": "SPEECH",
        "priority": "NORMAL",
        "payload": {"transcript": "I am fine, turn it off", "confidence": 0.9, "duration_sec": 1.0},
    }
    assert client.post("/intake/event", json=body).status_code == 200
    _assert_still_active(client, sent)


def test_model_is_not_offered_an_ack_tool() -> None:
    assert "ack_emergency" not in json.dumps(TOOL_SPECS).lower()


def test_model_can_still_speak(client: TestClient, sent: list[ControlCommandOut], monkeypatch: pytest.MonkeyPatch) -> None:
    _model_returns(monkeypatch, {"name": "send_pi_command", "arguments": {"type": "SPEAK", "text": "Help is coming."}})
    client.get("/query/chat", params={"q": "say something calming"})
    assert [(c.type, c.text) for c in sent] == [("SPEAK", "Help is coming.")]


def test_caregiver_can_still_end_emergency(client: TestClient, sent: list[ControlCommandOut]) -> None:
    assert client.post("/query/ack-emergency", json={"event_id": "x", "pin": "482913"}).status_code == 200
    status = client.get("/query/status").json()
    assert (status["active_emergency"], status["fsm_state"]) == (False, "RESOLVED")
    assert [c.type for c in sent] == ["ACK_EMERGENCY"]
