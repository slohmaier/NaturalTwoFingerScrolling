# -*- coding: UTF-8 -*-
# Scroll position tone for the Natural 2-finger scrolling add-on.
# This module must stay free of NVDA imports so it can be tested standalone.

import math

#: Lowest frequency of the NVDA progress bar beep, at scroll position 0.
PROGRESS_BEEP_MIN_HZ = 110.0

#: Length of one tone in milliseconds, matching the progress bar beep.
DURATION_MS = 40

#: Minimum time between two tones while scrolling, in milliseconds.
MIN_INTERVAL_MS = 250


def clampPercent(percent):
	"""Clamp a scroll position to 0..100, treating invalid values as 0."""
	try:
		value = float(percent)
	except (TypeError, ValueError):
		return 0.0
	if math.isnan(value):
		return 0.0
	return max(0.0, min(100.0, value))


def frequencyForPercent(percent, minHz=PROGRESS_BEEP_MIN_HZ):
	"""Return the tone frequency in Hz for a scroll position.

	This is the same mapping NVDA uses for its progress bar beep:
	``minHz * 2 ** (percent / 25)``, so 0 percent is 110 Hz, 25 percent is
	220 Hz, 50 percent is 440 Hz and 100 percent is 1760 Hz.
	"""
	return float(minHz) * 2.0 ** (clampPercent(percent) / 25.0)
