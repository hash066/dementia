from __future__ import annotations

import asyncio
import time
import uuid

import pytest

from phone.gemma import multimodal, router
from phone.gemma.client import GemmaClient
from phone.intake.validator import EventEnvelopeIn


def _image_envelope() -> EventEnvelopeIn:
    return EventEnvelopeIn(
        event_id=str(uuid.uuid4()),
        ts=int(time.time() * 1000),
        type="IMAGE",
        priority="NORMAL",
        payload={"image_base64": "Zm9v", "location": "kitchen"},
    )


@pytest.mark.asyncio
async def test_route_event_multimodal_speak_command(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_analyze(client: GemmaClient, *, modality: str, payload: dict) -> dict:
        return {
            "transcript": "",
            "assistant_response": "I see you found your glasses.",
            "caregiver_summary": "Patient located glasses in the kitchen.",
            "event_type": "OBJECT",
            "priority": "NORMAL",
            "entities": [],
            "medical_category": "none",
            "action_required": False,
        }

    monkeypatch.setattr(multimodal, "analyze_capture", fake_analyze)

    result = await router.route_event(_image_envelope(), GemmaClient(model_path=""))

    assert len(result.commands) == 1
    speak = result.commands[0]
    assert speak.type == "SPEAK"
    assert speak.text == "I see you found your glasses."
    uuid.UUID(speak.command_id)


@pytest.mark.asyncio
async def test_route_event_multimodal_emergency_alert(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_analyze(client: GemmaClient, *, modality: str, payload: dict) -> dict:
        return {
            "transcript": "",
            "assistant_response": "",
            "caregiver_summary": "Patient appears to have fallen near the stairs.",
            "event_type": "EMERGENCY",
            "priority": "CRITICAL",
            "entities": [],
            "medical_category": "none",
            "action_required": True,
        }

    monkeypatch.setattr(multimodal, "analyze_capture", fake_analyze)

    result = await router.route_event(_image_envelope(), GemmaClient(model_path=""))

    assert result.set_active_emergency is True
    assert result.set_fsm_state == "EMERGENCY_REQUESTED"
    alert = next(c for c in result.commands if c.type == "ALERT_NOTIFY")
    uuid.UUID(alert.command_id)
