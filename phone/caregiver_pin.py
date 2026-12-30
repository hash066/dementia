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

# client address -> (wrong tries in a row, time of the last one)
_wrong: dict[str, tuple[int, float]] = {}


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 100_000).hex()


def set_pin(pin: str) -> None:
    if not re.fullmatch(r"[0-9]{4,8}", pin):
        raise ValueError("The PIN must be 4 to 8 digits.")
    salt = secrets.token_bytes(16)
    with get_db().write() as conn:
        upsert.set_setting(conn, SETTING_KEY, f"{salt.hex()}:{_hash(pin, salt)}")


def generate_pin() -> str:
    """Set a random 6-digit PIN and return it. It cannot be read back later."""
    pin = f"{secrets.randbelow(1_000_000):06d}"
    set_pin(pin)
    return pin


def is_set() -> bool:
    return bool(upsert.get_setting(get_db().raw, SETTING_KEY))


def seconds_locked(client: str) -> float:
    count, last = _wrong.get(client, (0, 0.0))
    if count < MAX_WRONG:
        return 0.0
    remaining = last + LOCK_SECONDS - time.monotonic()
    if remaining <= 0:
        del _wrong[client]
        return 0.0
    return remaining


def verify(pin: str, client: str) -> bool:
    stored = upsert.get_setting(get_db().raw, SETTING_KEY)
    salt, _, expected = stored.partition(":")
    if expected and hmac.compare_digest(_hash(pin, bytes.fromhex(salt)), expected):
        _wrong.pop(client, None)
        return True
    count, _last = _wrong.get(client, (0, 0.0))
    _wrong[client] = (count + 1, time.monotonic())
    return False


def reset_attempts() -> None:
    _wrong.clear()
