# -*- coding: UTF-8 -*-
"""Unit tests for the pinch zoom math."""

import importlib.util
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
