# -*- coding: UTF-8 -*-
"""Unit tests for swallowed gesture matching and conflict collection."""

import importlib.util
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "bindings.py"
)

spec = importlib.util.spec_from_file_location("bindings", MODULE_PATH)
bindings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bindings)


def test_names_depend_on_settings():
	allNames = bindings.swallowedGestureNames(follow=True, horizontal=True, pinchZoom=True)
	assert "2finger_flickup" in allNames
	assert "2finger_flickleft" in allNames
	assert "2finger_flickupthendown" in allNames
	assert "2finger_pinchin" in allNames
	vertical = bindings.swallowedGestureNames(follow=True, horizontal=False, pinchZoom=False)
	assert "2finger_flickup" in vertical
	assert "2finger_flickleft" not in vertical
	assert "2finger_pinchin" not in vertical
	assert bindings.swallowedGestureNames(follow=False, horizontal=True, pinchZoom=True) == frozenset()


def test_identifier_matching_handles_modes_case_and_held_prefix():
	names = bindings.swallowedGestureNames(follow=True, horizontal=True, pinchZoom=True)
	assert bindings.isSwallowedIdentifier("ts:2finger_flickUp", names)
	assert bindings.isSwallowedIdentifier("ts(object):2finger_flickup", names)
	assert bindings.isSwallowedIdentifier("ts:hold+2finger_flickup", names)
	assert not bindings.isSwallowedIdentifier("ts:2finger_tap", names)
	assert not bindings.isSwallowedIdentifier("ts:2finger_double_tap", names)
	assert not bindings.isSwallowedIdentifier("kb:2finger_flickup", names)
	assert not bindings.isSwallowedIdentifier("", names)


def test_find_conflicts_groups_by_identifier():
	names = bindings.swallowedGestureNames(follow=True, horizontal=False, pinchZoom=False)
	bound = [
		("ts(object):2finger_flickUp", "Review previous line (Object navigation)"),
		("ts(object):2finger_flickUp", "Other command"),
		("ts:2finger_flickleft", "Word navigation"),
		("ts:2finger_double_tap", "NVDA menu"),
		("kb:a", "Letter a"),
	]
	conflicts = bindings.findConflicts(bound, names)
	assert len(conflicts) == 1
	identifier, commands = conflicts[0]
	assert identifier == "ts(object):2finger_flickUp"
	assert commands == ["Review previous line (Object navigation)", "Other command"]
