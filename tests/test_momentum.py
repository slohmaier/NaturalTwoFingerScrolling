# -*- coding: UTF-8 -*-
"""Unit tests for the pure momentum math.

Run with: python -m pytest tests -q
"""

import importlib.util
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "momentum.py"
)

spec = importlib.util.spec_from_file_location("momentum", MODULE_PATH)
momentum = importlib.util.module_from_spec(spec)
spec.loader.exec_module(momentum)


def test_ticks_have_a_minimum_and_use_absolute_speed():
	assert momentum.ticksForVelocity(0) == 2.0
	assert momentum.ticksForVelocity(-500) == momentum.ticksForVelocity(500) == 2.5


def test_ticks_grow_with_velocity():
	slow = momentum.ticksForVelocity(700)
	fast = momentum.ticksForVelocity(2100)
	assert slow < fast


def test_ticks_respect_maximum():
	assert momentum.ticksForVelocity(100000, maxTicks=15) == 15.0


def test_speed_percentage_scales_ticks():
	assert momentum.ticksForVelocity(1400, speedPercent=200) == 14.0


def test_duration_grows_with_ticks_and_is_capped():
	short = momentum.durationForTicks(2)
	long = momentum.durationForTicks(10)
	assert short < long
	assert long <= momentum.DURATION_MAX_MS
	assert momentum.durationForTicks(1000) == momentum.DURATION_MAX_MS


def test_steps_sum_to_total():
	total = 10
	steps = momentum.buildSteps(total, durationMs=momentum.durationForTicks(total))
	assert abs(sum(steps) - total) < 1e-9


def test_steps_decrease_monotonically():
	steps = momentum.buildSteps(5)
	assert all(a >= b for a, b in zip(steps, steps[1:]))


def test_empty_for_zero_ticks():
	assert momentum.buildSteps(0) == []


def test_movement_units_follow_direction_and_scale():
	assert momentum.unitsForMovement(-55, 55) == -120.0
	assert momentum.unitsForMovement(55, 55) == 120.0
	assert momentum.unitsForMovement(-27.5, 55) == -60.0


def test_horizontal_units_are_negated():
	assert momentum.unitsForMovement(-55, 55, isVertical=False) == 120.0
	assert momentum.unitsForMovement(55, 55, isVertical=False) == -120.0


def test_wheel_sign_moves_content_with_the_fingers():
	assert momentum.wheelDeltaSign(-100) == -1
	assert momentum.wheelDeltaSign(100) == 1
	assert momentum.wheelDeltaSign(-100, isVertical=False) == 1
	assert momentum.wheelDeltaSign(100, isVertical=False) == -1


def test_axis_stays_undecided_below_the_threshold():
	assert momentum.lockAxis(0, 0) is None
	assert momentum.lockAxis(3, -5) is None
	assert momentum.lockAxis(
		momentum.AXIS_LOCK_THRESHOLD_PX - 1,
		-(momentum.AXIS_LOCK_THRESHOLD_PX - 1),
	) is None


def test_axis_lock_picks_the_dominant_direction():
	assert momentum.lockAxis(40, 5) == momentum.AXIS_X
	assert momentum.lockAxis(-40, 5) == momentum.AXIS_X
	assert momentum.lockAxis(5, -40) == momentum.AXIS_Y
	assert momentum.lockAxis(5, 40) == momentum.AXIS_Y


def test_scrollable_range_from_view_size_and_extent():
	assert abs(momentum.scrollableRange(50.0, 500.0) - 500.0) < 1e-9
	assert momentum.scrollableRange(0, 500.0) is None
	assert momentum.scrollableRange(100, 500.0) is None
	assert momentum.scrollableRange(50.0, 0) is None


def test_percent_per_notch_uses_scrollable_range():
	rangePixels = momentum.scrollableRange(5.0, 777.0)
	value = momentum.percentPerNotch(5.0, 777.0)
	assert abs(rangePixels - 14763.0) < 1e-9
	assert abs(value - (120.0 / rangePixels * 100.0)) < 1e-9
	assert momentum.percentPerNotch(0, 777.0) == momentum.DEFAULT_PERCENT_PER_NOTCH
	assert momentum.percentPerNotch(100, 777.0) == momentum.DEFAULT_PERCENT_PER_NOTCH
	assert momentum.percentPerNotch(5.0, 0) == momentum.DEFAULT_PERCENT_PER_NOTCH
	assert momentum.percentPerNotch(5.0, 1) == momentum.MAX_PERCENT_PER_NOTCH


def test_percent_per_notch_moves_same_pixels_for_different_containers():
	for viewSize, extent in ((10.0, 900.0), (25.0, 500.0), (80.0, 932.0)):
		rangePixels = momentum.scrollableRange(viewSize, extent)
		notch = momentum.percentPerNotch(viewSize, extent)
		pixels = rangePixels * notch / 100.0
		assert abs(pixels - 120.0) < 1e-6


def test_percent_per_notch_allows_more_than_ten_percent_on_short_pages():
	rangePixels = momentum.scrollableRange(80.0, 932.0)
	notch = momentum.percentPerNotch(80.0, 932.0)
	assert abs(rangePixels - 233.0) < 1e-9
	assert abs(notch - (120.0 / 233.0 * 100.0)) < 1e-9
	assert notch > 10.0


def test_recent_velocity_steady_slow_drag():
	samples = [(i * 0.01, 100.0, 200.0 + i * 0.5) for i in range(12)]
	vx, vy = momentum.recentVelocity(samples, 0.115)
	assert abs(vx) < 1e-9
	assert abs(vy - 50.0) < 1e-6


def test_recent_velocity_is_zero_when_stationary_before_lift():
	samples = [(i * 0.01, 100.0, 200.0) for i in range(12)]
	vx, vy = momentum.recentVelocity(samples, 0.4)
	assert vx == 0.0 and vy == 0.0
	vx, vy = momentum.recentVelocity(samples, 0.13)
	assert abs(vx) < 1e-9 and abs(vy) < 1e-9


def test_recent_velocity_rejects_single_outlier():
	samples = [(i * 0.01, 100.0, 100.0 + i) for i in range(6)]
	samples.append((0.06, 100.0, 300.0))
	vx, vy = momentum.recentVelocity(samples, 0.065)
	assert abs(vx) < 1e-9
	assert abs(vy - 100.0) < 1e-6


def test_flick_threshold_is_used_for_slow_drags():
	assert momentum.FLICK_MIN_VELOCITY > 80.0


def test_is_flick_requires_speed_and_short_duration():
	assert momentum.isFlick(350.0, 0.35) is True
	assert momentum.isFlick(-700.0, 0.8) is True
	assert momentum.isFlick(101.0, 0.35) is False
	assert momentum.isFlick(1021.0, 1.288) is False
	assert momentum.isFlick(153.0, 2.442) is False
	assert momentum.isFlick(350.0, -0.1) is False


def test_scroll_percent_target_directions_and_clamping():
	notch = 0.8
	assert abs(momentum.scrollPercentTarget(50, 120, notch, True) - 49.2) < 1e-9
	assert abs(momentum.scrollPercentTarget(50, -120, notch, True) - 50.8) < 1e-9
	assert abs(momentum.scrollPercentTarget(50, 120, notch, False) - 50.8) < 1e-9
	assert abs(momentum.scrollPercentTarget(50, -120, notch, False) - 49.2) < 1e-9
	assert momentum.scrollPercentTarget(0.2, 120, notch, True) == 0.0
	assert momentum.scrollPercentTarget(99.8, -120, notch, True) == 100.0
