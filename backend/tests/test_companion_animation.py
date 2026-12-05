import math

import pytest

from app.companion import blink_visible, motion_offset


@pytest.mark.parametrize("state", [
    "waiting", "importing", "running", "thinking", "editing", "writing",
    "rendering", "paused", "done", "error", "unknown",
])
def test_motion_offsets_are_finite_and_bounded(state):
    for elapsed in (-1, 0, 0.2, 0.8, 2, 20):
        x, y = motion_offset(state, elapsed)
        assert math.isfinite(x) and math.isfinite(y)
        assert abs(x) <= 5 and abs(y) <= 8


def test_completion_and_error_reactions_settle():
    assert motion_offset("done", 2) == (0.0, 0.0)
    assert motion_offset("error", 2)[0] == 0.0


def test_idle_double_blink_is_limited_to_idle_poses():
    assert blink_visible("waiting", 4.1)
    assert blink_visible("importing", 4.4)
    assert not blink_visible("running", 4.1)
    assert not blink_visible("paused", 4.1)
    assert not blink_visible("waiting", 2.0)
