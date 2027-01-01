# -*- coding: UTF-8 -*-
"""Unit tests for follow delta coalescing.

Run with: python -m pytest tests -q
"""

import importlib.util
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "follow.py"
)

spec = importlib.util.spec_from_file_location("follow", MODULE_PATH)
follow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(follow)


def test_first_delta_schedules_and_next_deltas_coalesce():
	session = follow.FollowSession()
	assert session.add(-10, True) is True
	assert session.add(-15, True) is False
	assert session.add(4, False) is False
	items = session.take()
	assert sorted(items) == sorted([(-25.0, True), (4.0, False)])
	assert session.stats() == (3, 2, 1)


def test_should_reschedule_keeps_state_when_more_arrived():
	session = follow.FollowSession()
	assert session.add(-10, True) is True
	assert session.take() == [(-10.0, True)]
	assert session.shouldReschedule() is False
	# After the drain finished, a new delta must schedule again.
	assert session.add(-5, True) is True


def test_delta_during_drain_is_picked_up_on_reschedule():
	session = follow.FollowSession()
	assert session.add(-10, True) is True
	assert session.take() == [(-10.0, True)]
	assert session.add(-20, True) is False
	assert session.shouldReschedule() is True
	assert session.take() == [(-20.0, True)]
	assert session.shouldReschedule() is False


def test_separate_sessions_do_not_share_pending_state():
	first = follow.FollowSession(x=1, y=2)
	second = follow.FollowSession(x=3, y=4)
	assert first.add(-10, True) is True
	assert second.add(7, True) is True
	assert first.take() == [(-10.0, True)]
	assert second.take() == [(7.0, True)]
