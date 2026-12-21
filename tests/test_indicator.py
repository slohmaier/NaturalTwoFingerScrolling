# -*- coding: UTF-8 -*-
"""Unit tests for the scroll position tone.

Run with: python -m pytest tests -q
"""

import importlib.util
import math
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "indicator.py"
)

spec = importlib.util.spec_from_file_location("indicator", MODULE_PATH)
indicator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(indicator)


def test_frequency_matches_progress_bar_beep():
	assert indicator.frequencyForPercent(0) == 110.0
	assert indicator.frequencyForPercent(25) == 220.0
	assert indicator.frequencyForPercent(50) == 440.0
	assert indicator.frequencyForPercent(75) == 880.0
	assert indicator.frequencyForPercent(100) == 1760.0


def test_frequency_doubles_every_quarter():
	assert math.isclose(indicator.frequencyForPercent(12.5), 110.0 * 2 ** 0.5)
	assert math.isclose(indicator.frequencyForPercent(62.5), 440.0 * 2 ** 0.5)


def test_percent_is_clamped():
	assert indicator.frequencyForPercent(-20) == 110.0
	assert indicator.frequencyForPercent(150) == 1760.0
	assert indicator.frequencyForPercent(float("nan")) == 110.0
	assert indicator.frequencyForPercent("bad") == 110.0


def test_custom_minimum_frequency_is_used():
	assert indicator.frequencyForPercent(100, minHz=220.0) == 3520.0


def test_frequency_increases_with_position():
	values = [indicator.frequencyForPercent(p) for p in (0, 25, 50, 75, 100)]
	assert values == sorted(values)
