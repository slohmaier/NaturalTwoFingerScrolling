# -*- coding: UTF-8 -*-
"""Unit tests for two-finger tap detection."""

import importlib.util
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "taps.py"
)

spec = importlib.util.spec_from_file_location("taps", MODULE_PATH)
taps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(taps)


def _tap(detector, start, f1=1, f2=2, x=100, y=100):
	events = []
	events.extend(detector.down(f1, x, y, start))
	events.extend(detector.down(f2, x + 20, y, start + 0.01))
	events.extend(detector.up(f1, x, y, start + 0.05))
	events.extend(detector.up(f2, x + 20, y, start + 0.06))
	return events


def test_single_tap_is_emitted_after_plural_window():
	detector = taps.TapDetector()
	events = _tap(detector, 0.0)
	assert events == []
	assert detector.nextDeadline() == 0.25
	events = detector.tick(0.3)
	assert events == [("tap", 110.0, 100.0, 1, 0.0, 0.06)]


def test_double_triple_and_quadruple_tap():
	detector = taps.TapDetector()
	_tap(detector, 0.0)
	_tap(detector, 0.1)
	_tap(detector, 0.2)
	_tap(detector, 0.3)
	events = detector.tick(0.6)
	assert events[0][0] == "tap"
	assert events[0][3] == 4
	_tap(detector, 0.7)
	events = detector.tick(1.0)
	assert events[0][3] == 1


def test_tap_and_hold_is_emitted_while_held():
	detector = taps.TapDetector()
	_tap(detector, 0.0)
	events = []
	events.extend(detector.down(3, 100, 100, 0.08))
	events.extend(detector.down(4, 120, 100, 0.09))
	assert events == []
	events = detector.tick(0.34)
	assert events == [("tapandhold", 110.0, 100.0, 1, 0.0, 0.34)]
	assert detector.contactConsumed
	detector.up(3, 100, 100, 0.5)
	detector.up(4, 120, 100, 0.5)
	assert detector.tick(1.0) == []
	assert not detector.contactConsumed


def test_double_tap_and_hold_inherits_count():
	detector = taps.TapDetector()
	_tap(detector, 0.0)
	_tap(detector, 0.08)
	detector.down(3, 100, 100, 0.16)
	detector.down(4, 120, 100, 0.17)
	events = detector.tick(0.42)
	assert len(events) == 1
	assert events[0][0] == "tapandhold"
	assert events[0][3] == 2


def test_moving_finger_cancels_tap():
	detector = taps.TapDetector()
	detector.down(1, 100, 100, 0.0)
	detector.down(2, 120, 100, 0.01)
	detector.move(1, 100, 115, 0.03)
	detector.up(1, 100, 115, 0.05)
	detector.up(2, 120, 100, 0.06)
	assert detector.tick(0.5) == []


def test_third_finger_cancels_tap():
	detector = taps.TapDetector()
	detector.down(1, 100, 100, 0.0)
	detector.down(2, 120, 100, 0.01)
	detector.down(3, 140, 100, 0.02)
	detector.up(1, 100, 100, 0.05)
	detector.up(2, 120, 100, 0.06)
	detector.up(3, 140, 100, 0.07)
	assert detector.tick(0.5) == []


def test_up_for_unknown_finger_is_ignored():
	detector = taps.TapDetector()
	detector.down(1, 100, 100, 0.0)
	detector.down(2, 120, 100, 0.01)
	detector.up(3, 110, 100, 0.02)
	detector.up(1, 100, 100, 0.03)
	detector.up(2, 120, 100, 0.04)
	assert detector.tick(0.5) != []


def test_tap_started_after_deadline_starts_new_count():
	detector = taps.TapDetector()
	_tap(detector, 0.0)
	events = _tap(detector, 0.4)
	assert events == [("tap", 110.0, 100.0, 1, 0.0, 0.06)]
	events = detector.tick(0.7)
	assert events[0][3] == 1
