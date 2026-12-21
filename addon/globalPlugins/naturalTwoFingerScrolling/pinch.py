# -*- coding: UTF-8 -*-
# Pinch zoom math for the Natural 2-finger scrolling add-on.
# This module must stay free of NVDA imports so it can be tested standalone.

import math

#: Minimum absolute change in finger distance for a pinch to be recognized, in pixels.
MIN_DISTANCE_CHANGE_PX = 12.0

#: Relative distance change for a pinch, as a fraction of the starting distance.
MIN_DISTANCE_CHANGE_RATIO = 0.06

#: Distance ratio for one zoom wheel notch.
ZOOM_STEP_RATIO = 1.08

#: Wheel delta units per notch.
WHEEL_DELTA = 120

#: Maximum pending wheel delta kept while waiting for throttle intervals.
MAX_PENDING_DELTA = 3 * WHEEL_DELTA


def distance(x1, y1, x2, y2):
	"""Return the distance between two touch points in pixels."""
	return math.hypot(x2 - x1, y2 - y1)


def midpoint(x1, y1, x2, y2):
	"""Return the midpoint between two touch points."""
	return (x1 + x2) / 2.0, (y1 + y2) / 2.0


def isPinchLock(startDistance, currentDistance):
	"""Return whether the distance change is large enough to lock a pinch."""
	threshold = max(MIN_DISTANCE_CHANGE_PX, abs(startDistance) * MIN_DISTANCE_CHANGE_RATIO)
	return abs(currentDistance - startDistance) >= threshold


def zoomSteps(startDistance, currentDistance, stepRatio=ZOOM_STEP_RATIO):
	"""Return the signed total number of zoom wheel notches for a pinch."""
	if startDistance <= 0 or currentDistance <= 0 or stepRatio <= 1.0:
		return 0
	ratio = currentDistance / startDistance
	steps = math.log(ratio) / math.log(stepRatio)
	return int(steps)


def wheelDeltaForSteps(steps):
	"""Return the wheel delta for a number of zoom notches."""
	return int(steps) * WHEEL_DELTA


class PinchAccumulator:
	"""Accumulates wheel deltas from pinch distance changes."""

	def __init__(self, startDistance, stepRatio=ZOOM_STEP_RATIO):
		self._stepRatio = float(stepRatio)
		self._lastDistance = max(1e-6, float(startDistance))
		self._pending = 0.0

	def accumulate(self, distance):
		"""Feed a new finger distance and add the corresponding wheel delta."""
		if distance <= 0 or self._stepRatio <= 1.0:
			return
		ratio = float(distance) / self._lastDistance
		self._lastDistance = float(distance)
		if ratio > 0:
			self._pending += math.log(ratio) / math.log(self._stepRatio) * WHEEL_DELTA
		if self._pending > MAX_PENDING_DELTA:
			self._pending = float(MAX_PENDING_DELTA)
		elif self._pending < -MAX_PENDING_DELTA:
			self._pending = float(-MAX_PENDING_DELTA)

	def take(self, fullNotches=True):
		"""Take the wheel delta to send now.

		With full notches, at most one notch is returned. Without, the whole
		integer pending delta is returned.
		"""
		if fullNotches:
			if self._pending >= WHEEL_DELTA:
				delta = WHEEL_DELTA
			elif self._pending <= -WHEEL_DELTA:
				delta = -WHEEL_DELTA
			else:
				delta = 0
		else:
			delta = int(self._pending)
		self._pending -= delta
		return delta
