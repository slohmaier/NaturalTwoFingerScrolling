# -*- coding: UTF-8 -*-
"""Unit tests for the precision touchpad helper math.

Run with: python -m pytest tests -q
"""

import importlib.util
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "touchpad.py"
)

spec = importlib.util.spec_from_file_location("touchpad", MODULE_PATH)
touchpad = importlib.util.module_from_spec(spec)
spec.loader.exec_module(touchpad)


def test_himetric_for_pixels_maps_one_notch_per_pixels_per_tick():
	assert abs(touchpad.himetricForPixels(55.0, 55.0) - touchpad.HIMETRIC_PER_NOTCH) < 1e-9
	assert abs(touchpad.himetricForPixels(27.5, 55.0) - touchpad.HIMETRIC_PER_NOTCH / 2) < 1e-9
	assert touchpad.himetricForPixels(-55.0, 55.0) < 0


def test_start_contacts_has_room_in_movement_direction():
	up = touchpad.startContacts(0.0, -100.0)
	assert up[0][1] > touchpad.DEVICE_HEIGHT / 2
	assert up[0][1] == up[1][1]
	down = touchpad.startContacts(0.0, 100.0)
	assert down[0][1] < touchpad.DEVICE_HEIGHT / 2
	left = touchpad.startContacts(-100.0, 0.0)
	assert left[0][0] > touchpad.DEVICE_WIDTH / 2
	right = touchpad.startContacts(100.0, 0.0)
	assert right[1][0] < touchpad.DEVICE_WIDTH / 2


def test_glide_steps_sum_and_decrease():
	steps = touchpad.buildGlideSteps(1200.0, 500.0)
	assert abs(sum(steps) - 1200.0) < 1e-9
	assert all(a >= b for a, b in zip(steps, steps[1:]))
	assert touchpad.buildGlideSteps(0.0, 500.0) == []
