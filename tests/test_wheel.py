# -*- coding: UTF-8 -*-
"""Unit tests for the wheel worker helper math.

Run with: python -m pytest tests -q
"""

import importlib.util
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "wheel.py"
)

spec = importlib.util.spec_from_file_location("wheel", MODULE_PATH)
wheel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wheel)


def test_wheel_units_match_finger_pixels():
	for pixels in (10.0, 27.5, 55.0, 120.0):
		units = wheel.wheelUnitsForPixels(pixels, isVertical=True, scrollGain=1.0)
		content = units * wheel.CONTENT_PIXELS_PER_WHEEL_UNIT
		assert abs(content - pixels) < 1e-9
	assert wheel.wheelUnitsForPixels(55.0, isVertical=False, scrollGain=1.0) < 0
	assert abs(
		wheel.wheelUnitsForPixels(55.0, isVertical=True, scrollGain=1.5)
		- wheel.wheelUnitsForPixels(55.0, isVertical=True, scrollGain=1.0) * 1.5
	) < 1e-9


def test_split_wheel_delta_accumulates_fractional_units():
	accumulator = 0.0
	steps = []
	for _ in range(12):
		step, accumulator = wheel.splitWheelDelta(accumulator, 0.75)
		steps.append(step)
	assert steps == [0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1]
	assert sum(steps) == 9
	assert abs(accumulator) < 1e-9


def test_glide_steps_sum_and_decrease():
	steps = wheel.buildGlideSteps(1200.0, 500.0)
	assert abs(sum(steps) - 1200.0) < 1e-9
	assert all(a >= b for a, b in zip(steps, steps[1:]))
	assert wheel.buildGlideSteps(0.0, 500.0) == []


def test_input_structure_size():
	import ctypes

	assert ctypes.sizeof(wheel.INPUT) == 40
	assert ctypes.sizeof(wheel.MOUSEINPUT) == 32
