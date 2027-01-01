# -*- coding: UTF-8 -*-
# Two-finger tap detection for the Natural 2-finger scrolling add-on.
# This module must stay free of NVDA imports so it can be tested standalone.

import math

#: Maximum time a finger may stay down to count as a tap, in seconds.
TAP_TIMEOUT = 0.25

#: Time two fingers must stay down without moving to become a hold, in seconds.
HOLD_TIMEOUT = 0.25

#: Maximum movement of one finger from its start point for a tap, in pixels.
MAX_DRIFT = 10.0

#: Highest tap count emitted in a gesture identifier.
MAX_COUNT = 4


class TapDetector:
	"""Detects two-finger taps, plural taps and tap-and-hold from raw finger events.

	Events returned are tuples ``(kind, x, y, count, startTime, endTime)``
	where kind is ``"tap"`` or ``"tapandhold"``.
	"""

	def __init__(self, tapTimeout=TAP_TIMEOUT, holdTimeout=HOLD_TIMEOUT, maxDrift=MAX_DRIFT):
		self._tapTimeout = float(tapTimeout)
		self._holdTimeout = float(holdTimeout)
		self._maxDrift = float(maxDrift)
		self._fingers = {}
		self._candidate = None
		self._pending = None

	def reset(self):
		self._fingers.clear()
		self._candidate = None
		self._pending = None

	@property
	def contactConsumed(self):
		return bool(self._candidate and self._candidate.get("consumed"))

	@staticmethod
	def _tapEvent(pending):
		return (
			"tap",
			pending["x"],
			pending["y"],
			pending["count"],
			pending["startTime"],
			pending["endTime"],
		)

	def _expire(self, now):
		if self._pending is None:
			return []
		if self._pending.get("frozen"):
			return []
		if now < self._pending["deadline"]:
			return []
		pending = self._pending
		self._pending = None
		return [self._tapEvent(pending)]

	def _drifted(self, finger, x, y):
		return math.hypot(x - finger["x0"], y - finger["y0"]) > self._maxDrift

	def _flushPending(self, now):
		events = self._expire(now)
		if self._pending is not None:
			pending = self._pending
			self._pending = None
			events.append(self._tapEvent(pending))
		return events

	def _invalidateCandidate(self, now):
		if self._candidate is None:
			return []
		self._candidate = None
		return self._flushPending(now)

	def _startCandidate(self, now):
		ids = list(self._fingers)
		fingers = [self._fingers[i] for i in ids]
		startTime = min(f["down"] for f in fingers)
		self._candidate = {
			"ids": ids,
			"startTime": startTime,
			"x": sum(f["x0"] for f in fingers) / 2.0,
			"y": sum(f["y0"] for f in fingers) / 2.0,
			"results": {},
			"consumed": False,
			"mergePending": self._pending is not None and startTime < self._pending["deadline"],
			"holdSeen": False,
		}
		if self._candidate["mergePending"]:
			self._pending["frozen"] = True
		self._candidate["deadline"] = startTime + self._tapTimeout
		self._candidate["holdDeadline"] = startTime + self._holdTimeout

	def _checkHold(self, now):
		candidate = self._candidate
		if candidate is None or candidate["consumed"] or candidate["holdSeen"]:
			return []
		if candidate["results"]:
			return []
		if len(self._fingers) != 2:
			return []
		for fingerId, finger in self._fingers.items():
			if fingerId not in candidate["ids"]:
				return []
			if self._drifted(finger, finger["x"], finger["y"]):
				return []
		if now < candidate["holdDeadline"]:
			return []
		candidate["holdSeen"] = True
		if not candidate["mergePending"] or self._pending is None:
			return []
		pending = self._pending
		self._pending = None
		candidate["consumed"] = True
		return [
			(
				"tapandhold",
				pending["x"],
				pending["y"],
				pending["count"],
				pending["startTime"],
				now,
			),
		]

	def _expireCandidate(self, now):
		candidate = self._candidate
		if candidate is None or candidate["consumed"]:
			return []
		if now < candidate["deadline"]:
			return []
		if candidate["results"]:
			return self._invalidateCandidate(now)
		return self._invalidateCandidate(now)

	def down(self, fingerId, x, y, now):
		events = self._expire(now)
		if fingerId in self._fingers:
			events.extend(self.move(fingerId, x, y, now))
			return events
		if len(self._fingers) >= 2:
			events.extend(self._invalidateCandidate(now))
		self._fingers[fingerId] = {"x0": x, "y0": y, "x": x, "y": y, "down": now}
		if len(self._fingers) == 2:
			if self._candidate is not None and not self._candidate.get("consumed"):
				events.extend(self._invalidateCandidate(now))
			self._startCandidate(now)
		elif len(self._fingers) > 2:
			if self._candidate is not None and self._candidate.get("consumed"):
				self._candidate = None
			else:
				events.extend(self._invalidateCandidate(now))
		events.extend(self._checkHold(now))
		return events

	def move(self, fingerId, x, y, now):
		events = self._expire(now)
		finger = self._fingers.get(fingerId)
		if finger is None:
			return events
		finger["x"] = x
		finger["y"] = y
		if self._drifted(finger, x, y):
			if self._candidate is not None and not self._candidate.get("consumed"):
				events.extend(self._invalidateCandidate(now))
		events.extend(self._checkHold(now))
		return events

	def up(self, fingerId, x, y, now):
		events = self._expire(now)
		finger = self._fingers.pop(fingerId, None)
		candidate = self._candidate
		if candidate is None or finger is None:
			return events
		if fingerId not in candidate["ids"]:
			return events
		if candidate["consumed"]:
			if not self._fingers:
				self._candidate = None
			return events
		duration = now - finger["down"]
		drift = math.hypot(x - finger["x0"], y - finger["y0"])
		valid = duration <= self._tapTimeout and drift <= self._maxDrift
		candidate["results"][fingerId] = (valid, now)
		remaining = [i for i in candidate["ids"] if i in self._fingers]
		if remaining:
			if not valid:
				events.extend(self._invalidateCandidate(now))
			return events
		allValid = all(result[0] for result in candidate["results"].values())
		if not allValid:
			events.extend(self._invalidateCandidate(now))
			return events
		endTime = max(result[1] for result in candidate["results"].values())
		if self._pending is not None and candidate["mergePending"]:
			count = min(MAX_COUNT, self._pending["count"] + 1)
			x = self._pending["x"]
			y = self._pending["y"]
			startTime = self._pending["startTime"]
			self._pending = None
		else:
			count = 1
			x = candidate["x"]
			y = candidate["y"]
			startTime = candidate["startTime"]
		self._pending = {
			"x": x,
			"y": y,
			"count": count,
			"startTime": startTime,
			"endTime": endTime,
			"deadline": candidate["startTime"] + self._tapTimeout,
			"frozen": False,
		}
		self._candidate = None
		return events

	def tick(self, now):
		events = self._expire(now)
		events.extend(self._checkHold(now))
		events.extend(self._expireCandidate(now))
		events.extend(self._expire(now))
		return events

	def nextDeadline(self):
		deadlines = []
		if self._pending is not None and not self._pending.get("frozen"):
			deadlines.append(self._pending["deadline"])
		candidate = self._candidate
		if candidate is not None and not candidate["consumed"]:
			if candidate["mergePending"] and not candidate["holdSeen"]:
				deadlines.append(candidate["holdDeadline"])
			deadlines.append(candidate["deadline"])
		return min(deadlines) if deadlines else None
