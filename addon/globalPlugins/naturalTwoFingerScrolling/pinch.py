# -*- coding: UTF-8 -*-
# Pinch zoom math for the Natural 2-finger scrolling add-on.
# This module must stay free of NVDA imports so it can be tested standalone.

import math

#: Minimum absolute change in finger distance for a pinch to be recognized, in pixels.
MIN_DISTANCE_CHANGE_PX = 12.0

#: Relative distance change for a pinch, as a fraction of the starting distance.
MIN_DISTANCE_CHANGE_RATIO = 0.06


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
