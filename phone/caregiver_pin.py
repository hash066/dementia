"""The caregiver PIN that must be given to end an emergency.

Only a salted hash is stored. Whoever has access to the hub machine can always set a new PIN
with `python -m phone.scripts.caregiver_pin`, so a forgotten PIN never locks a caregiver out.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time

from phone.memory import upsert
from phone.memory.db import get_db

SETTING_KEY = "caregiver_pin_hash"
MAX_WRONG = 5
LOCK_SECONDS = 60.0

# client address -> (wrong tries in a row, time of the last one); forgotten after LOCK_SECONDS
_wrong: dict[str, tuple[int, float]] = {}
_wrong_for = ""  # the PIN hash those tries were made against


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 100_000).hex()


def _salted(pin: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_hash(pin, salt)}"


def _random_pin() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def set_pin(pin: str) -> None:
    if not re.fullmatch(r"[0-9]{4,8}", pin):
        raise ValueError("The PIN must be 4 to 8 digits.")
    with get_db().write() as conn:
        upsert.set_setting(conn, SETTING_KEY, _salted(pin))


def generate_pin() -> str:
    """Set a random 6-digit PIN and return it. It cannot be read back later."""
    pin = _random_pin()
    set_pin(pin)
    return pin


def create_first_pin() -> str | None:
    """Set a random PIN if there is none yet and return it, or None if one already exists.

    Safe when several hub processes start together: only the one whose PIN was kept gets it back.
    """
    pin = _random_pin()
    mine = _salted(pin)
    with get_db().write() as conn:
        upsert.add_setting(conn, SETTING_KEY, mine)
    return pin if upsert.get_setting(get_db().raw, SETTING_KEY) == mine else None


def _stored() -> str:
    """The stored PIN hash. Changing the PIN, even from another process, lifts every block."""
    global _wrong_for
    stored = upsert.get_setting(get_db().raw, SETTING_KEY)
    if stored != _wrong_for:
        _wrong.clear()
        _wrong_for = stored
    return stored


def seconds_locked(client: str) -> float:
    _stored()
    count, last = _wrong.get(client, (0, 0.0))
    return max(0.0, last + LOCK_SECONDS - time.monotonic()) if count >= MAX_WRONG else 0.0


def verify(pin: str, client: str) -> bool:
    salt, _, expected = _stored().partition(":")
    if expected and hmac.compare_digest(_hash(pin, bytes.fromhex(salt)), expected):
        _wrong.pop(client, None)
        return True
    now = time.monotonic()
    for address in [a for a, (_count, last) in _wrong.items() if now - last >= LOCK_SECONDS]:
        del _wrong[address]
    count, _last = _wrong.get(client, (0, 0.0))
    _wrong[client] = (count + 1, now)
    return False


def reset_attempts() -> None:
    _wrong.clear()
