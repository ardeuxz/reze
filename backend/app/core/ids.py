"""UUIDv7 keys and UTC timestamps (docs/decisions/0002-conventions.md)."""
import os
import threading
import time
import uuid
from datetime import datetime, timezone

_lock = threading.Lock()
_last = [0, 0]  # last ms, last 12-bit counter


def uuid7() -> str:
    """RFC 9562 UUIDv7: 48-bit Unix ms timestamp, version 7, variant 10, 12-bit counter, 62 random bits.

    Strictly increasing within this process (RFC 9562 method 1): ids made in the same millisecond keep their
    creation order, so sorting by (created_at, id) replays audit events in the order they happened.
    """
    with _lock:
        ms = time.time_ns() // 1_000_000
        if ms > _last[0]:
            _last[0], _last[1] = ms, int.from_bytes(os.urandom(2), "big") & 0x7FF  # random start, room to count
        else:  # same (or earlier, after a clock step back) millisecond: keep counting
            _last[1] += 1
            if _last[1] > 0xFFF:  # counter exhausted: borrow the next millisecond
                _last[0], _last[1] = _last[0] + 1, 0
        ms, counter = _last
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76                                          # version
    value |= counter << 64                                      # rand_a used as a monotonic counter
    value |= 0b10 << 62                                         # variant
    value |= int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)  # rand_b
    return str(uuid.UUID(int=value))


def utcnow() -> str:
    """UTC ISO-8601 with millisecond precision and a Z suffix."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
