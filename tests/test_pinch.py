# -*- coding: UTF-8 -*-
"""Unit tests for the pinch zoom math."""

import importlib.util
import math
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "pinch.py"
)

spec = importlib.util.spec_from_file_location("pinch", MODULE_PATH)
pinch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pinch)


def test_distance_and_midpoint():
	assert pinch.distance(0, 0, 3, 4) == 5.0
	assert pinch.midpoint(0, 0, 10, 20) == (5.0, 10.0)


def test_pinch_lock_uses_absolute_and_relative_threshold():
	assert not pinch.isPinchLock(100, 110)
	assert pinch.isPinchLock(100, 130)
	assert pinch.isPinchLock(100, 70)
	assert not pinch.isPinchLock(1000, 1050)
	assert pinch.isPinchLock(1000, 850)


def test_zoom_steps_follow_distance_ratio():
	assert pinch.zoomSteps(100, 100) == 0
	assert pinch.zoomSteps(100, 150) > 0
	assert pinch.zoomSteps(100, 50) < 0
	assert pinch.zoomSteps(0, 100) == 0


def test_wheel_delta_for_steps():
	assert pinch.wheelDeltaForSteps(2) == 240
	assert pinch.wheelDeltaForSteps(-3) == -360


def test_accumulator_emits_fractional_deltas():
	accumulator = pinch.PinchAccumulator(100)
	total = 0
	for distance in (101, 104, 108, 114, 121, 130):
		accumulator.accumulate(distance)
		total += accumulator.take(fullNotches=False)
	expected = int(math.log(130 / 100) / math.log(pinch.ZOOM_STEP_RATIO) * 120)
	assert total == expected
	assert total > 120
	assert total < 120 * 4


def test_accumulator_direction_reversal_cancels_pending():
	accumulator = pinch.PinchAccumulator(100)
	accumulator.accumulate(110)
	first = accumulator.take(fullNotches=False)
	accumulator.accumulate(100)
	back = accumulator.take(fullNotches=False)
	assert first > 0
	assert back < 0
	assert abs(first + back) < 120


def test_accumulator_full_notches_sends_one_notch_at_a_time():
	accumulator = pinch.PinchAccumulator(100)
	deltas = []
	for distance in (105, 115, 130, 150):
		accumulator.accumulate(distance)
		deltas.append(accumulator.take(fullNotches=True))
	assert all(delta in (-120, 0, 120) for delta in deltas)
	assert any(delta == 120 for delta in deltas)
	more = []
	for _ in range(5):
		more.append(accumulator.take(fullNotches=True))
	assert all(delta in (-120, 0, 120) for delta in more)


def test_accumulator_pending_is_bounded():
	accumulator = pinch.PinchAccumulator(100)
	accumulator.accumulate(1000)
	assert accumulator.take(fullNotches=True) == 120
	assert accumulator.take(fullNotches=False) == pinch.MAX_PENDING_DELTA - 120
