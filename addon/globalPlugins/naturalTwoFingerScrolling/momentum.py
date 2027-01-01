# -*- coding: UTF-8 -*-
# Pure momentum math for the Natural 2-finger scrolling add-on.
# This module must stay free of NVDA imports so it can be tested standalone.

#: Duration base of the animation in milliseconds.
DURATION_BASE_MS = 250

#: Extra duration per wheel tick in milliseconds.
DURATION_PER_TICK_MS = 40

#: Upper limit for the animation duration in milliseconds.
DURATION_MAX_MS = 900

#: Duration of one animation step in milliseconds.
INTERVAL_MS = 16

#: Roughly how many pixels per second map to one wheel tick.
PIXELS_PER_TICK = 200.0

#: Falloff exponent. Higher values concentrate the movement at the beginning.
DECAY = 1.8

#: Wheel delta units per notch, as defined by Windows.
WHEEL_DELTA_UNITS = 120

#: Roughly how many content pixels one standard wheel notch scrolls.
WHEEL_SCROLL_PIXELS = 120.0

#: Percent per notch used when the view size or extent is unknown.
DEFAULT_PERCENT_PER_NOTCH = 0.8

#: Bounds for the derived percent per notch.
MIN_PERCENT_PER_NOTCH = 0.05
MAX_PERCENT_PER_NOTCH = 100.0

#: Finger movement in pixels after which the dominant axis of a gesture wins.
AXIS_LOCK_THRESHOLD_PX = 12.0

#: Minimum lift velocity for a two-finger flick, in pixels per second.
FLICK_MIN_VELOCITY = 120.0

#: Maximum gesture duration for a two-finger flick, in seconds.
FLICK_MAX_DURATION_S = 0.8

#: Window and stationarity limits for the lift velocity estimator, in seconds.
VELOCITY_WINDOW_S = 0.12
VELOCITY_STILL_LIMIT_S = 0.12

#: Longest valid sample gap and highest plausible touch velocity for the estimator.
VELOCITY_MAX_SAMPLE_GAP_S = 0.08
VELOCITY_MAX_PX_PER_S = 10000.0

#: Axis names used for the per-session axis lock.
AXIS_X = "x"
AXIS_Y = "y"


def unitsForMovement(deltaPixels, pixelsPerTick=55.0, isVertical=True):
	"""Convert a finger movement in pixels into wheel delta units.

	The returned units move the content with the fingers. For the vertical
	axis, negative input (fingers moving up) yields negative units, which
	scroll the content forward. The horizontal wheel is defined the other way
	round, so horizontal units are negated.
	"""
	pixels = max(1.0, float(pixelsPerTick))
	units = float(deltaPixels) / pixels * WHEEL_DELTA_UNITS
	return units if isVertical else -units


def wheelDeltaSign(velocityPxPerSecond, isVertical=True):
	"""Return the wheel delta sign that moves the content with the fingers.

	:param velocityPxPerSecond: Velocity of the fingers, signed.
	:param isVertical: Whether the movement happens on the vertical axis.
	:return: -1 or 1.
	"""
	negative = float(velocityPxPerSecond) < 0
	if isVertical:
		return -1 if negative else 1
	return 1 if negative else -1


def _median(values):
	ordered = sorted(values)
	count = len(ordered)
	if count % 2:
		return ordered[count // 2]
	mid = count // 2
	return (ordered[mid - 1] + ordered[mid]) / 2.0


def isFlick(velocityPxPerSecond, durationSeconds):
	"""Return whether a lift velocity and gesture duration describe a flick."""
	try:
		velocity = abs(float(velocityPxPerSecond))
		duration = float(durationSeconds)
	except (TypeError, ValueError):
		return False
	return velocity >= FLICK_MIN_VELOCITY and 0.0 <= duration <= FLICK_MAX_DURATION_S


def recentVelocity(samples, endTime, window=VELOCITY_WINDOW_S, stillLimit=VELOCITY_STILL_LIMIT_S):
	"""Return a robust (vx, vy) in pixels per second from recent midpoint samples.

	``samples`` is a sequence of ``(time, x, y)`` tuples. Samples are ignored if
	the finger was stationary before lift, and per-interval velocities are
	median-filtered so a single lift glitch cannot produce a false flick.
	"""
	if not samples:
		return 0.0, 0.0
	lastTime = float(samples[-1][0])
	if float(endTime) - lastTime > float(stillLimit):
		return 0.0, 0.0
	windowStart = lastTime - float(window)
	recent = [sample for sample in samples if float(sample[0]) >= windowStart]
	if len(recent) < 2:
		return 0.0, 0.0
	span = float(recent[-1][0]) - float(recent[0][0])
	if span < 0.02:
		return 0.0, 0.0
	vxs = []
	vys = []
	for first, second in zip(recent, recent[1:]):
		dt = float(second[0]) - float(first[0])
		if dt < 0.004 or dt > VELOCITY_MAX_SAMPLE_GAP_S:
			continue
		vx = (float(second[1]) - float(first[1])) / dt
		vy = (float(second[2]) - float(first[2])) / dt
		if abs(vx) > VELOCITY_MAX_PX_PER_S or abs(vy) > VELOCITY_MAX_PX_PER_S:
			continue
		vxs.append(vx)
		vys.append(vy)
	if not vxs:
		return 0.0, 0.0
	return _median(vxs), _median(vys)


def lockAxis(deltaX, deltaY, threshold=AXIS_LOCK_THRESHOLD_PX):
	"""Return the axis a gesture is scrolling on, or None while undecided.

	The axis is locked once one direction has passed the threshold, so that a
	slightly diagonal flick does not scroll both ways at once.

	:param deltaX: Horizontal movement since the gesture started, in pixels.
	:param deltaY: Vertical movement since the gesture started, in pixels.
	:param threshold: Movement needed before an axis is chosen, in pixels.
	:return: ``"x"``, ``"y"`` or None.
	"""
	x = abs(float(deltaX))
	y = abs(float(deltaY))
	if max(x, y) < float(threshold):
		return None
	return AXIS_X if x > y else AXIS_Y


def ticksForVelocity(velocityPxPerSecond, speedPercent=100.0, maxTicks=15.0):
	"""Convert a measured flick velocity into a number of wheel ticks.

	:param velocityPxPerSecond: Absolute flick speed in pixels per second.
	:param speedPercent: User configured speed scaling, 100 means unchanged.
	:param maxTicks: Upper limit for one gesture.
	:return: A float number of wheel ticks, at least 2 and at most maxTicks.
	"""
	try:
		velocity = abs(float(velocityPxPerSecond))
	except (TypeError, ValueError):
		return 2.0
	ticks = velocity / PIXELS_PER_TICK * (float(speedPercent) / 100.0)
	return max(2.0, min(float(maxTicks), ticks))


def durationForTicks(totalTicks):
	"""Return a sensible animation duration for the given amount of wheel ticks."""
	duration = DURATION_BASE_MS + int(DURATION_PER_TICK_MS * max(0.0, float(totalTicks)))
	return max(DURATION_BASE_MS, min(DURATION_MAX_MS, duration))


def scrollableRange(viewSizePercent, extentPixels):
	"""Return the scrollable range in pixels from the viewport extent and view size.

	UIA reports the viewport size as a percentage of the total content height.
	The scrollable range is the total content height minus the viewport height,
	which is what UIA's 0 to 100 percent scroll position spans.
	"""
	try:
		viewSize = float(viewSizePercent)
		extent = float(extentPixels)
	except (TypeError, ValueError):
		return None
	if viewSize <= 0 or viewSize >= 100 or extent <= 0:
		return None
	content = extent * 100.0 / viewSize
	return max(0.0, content - extent)


def percentPerNotch(viewSizePercent, extentPixels, wheelPixels=WHEEL_SCROLL_PIXELS):
	"""Return how many scroll percent one wheel notch covers.

	UIA exposes the viewport size as a percentage of the scrollable content,
	and the scroll percent spans 0 to 100 across the scrollable range (content
	height minus viewport height). The wheel step is converted to pixels of that
	range so that a notch moves the same physical distance on every container.
	"""
	try:
		pixels = float(wheelPixels)
	except (TypeError, ValueError):
		return DEFAULT_PERCENT_PER_NOTCH
	rangePixels = scrollableRange(viewSizePercent, extentPixels)
	if rangePixels is None or rangePixels <= 0 or pixels <= 0:
		return DEFAULT_PERCENT_PER_NOTCH
	value = pixels / rangePixels * 100.0
	return max(MIN_PERCENT_PER_NOTCH, min(MAX_PERCENT_PER_NOTCH, value))


def scrollPercentTarget(currentPercent, wheelDelta, percentPerNotch, isVertical=True):
	"""Return the target ScrollPattern percent for a wheel delta.

	Positive vertical wheel deltas scroll backward (toward 0 percent), while
	positive horizontal wheel deltas scroll forward (toward 100 percent).
	The result is clamped to the valid 0..100 range.
	"""
	try:
		current = float(currentPercent)
	except (TypeError, ValueError):
		current = 0.0
	try:
		notch = float(percentPerNotch)
		delta = float(wheelDelta) / WHEEL_DELTA_UNITS * notch
	except (TypeError, ValueError):
		delta = 0.0
	target = current - delta if isVertical else current + delta
	return max(0.0, min(100.0, target))


def buildSteps(totalTicks, durationMs=320, intervalMs=INTERVAL_MS, decay=DECAY):
	"""Split a total amount of wheel ticks into decaying per-step amounts.

	The returned list sums exactly to totalTicks and decreases monotonically,
	which produces the gliding feel after the fingers leave the screen.

	:param totalTicks: Total number of wheel ticks to distribute.
	:param durationMs: Length of the animation in milliseconds.
	:param intervalMs: Length of one step in milliseconds.
	:param decay: Falloff exponent, higher means faster deceleration.
	:return: List of floats, one per animation step.
	"""
	total = max(0.0, float(totalTicks))
	if total <= 0:
		return []
	steps = max(1, int(round(float(durationMs) / float(intervalMs))))
	weights = [(1.0 - (index / steps)) ** decay for index in range(steps)]
	weightSum = sum(weights)
	if weightSum <= 0:
		weights = [1.0]
		weightSum = 1.0
	return [total * weight / weightSum for weight in weights]
