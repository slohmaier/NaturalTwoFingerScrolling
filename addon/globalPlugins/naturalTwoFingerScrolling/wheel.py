# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: worker-thread smooth wheel backend.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Frame-paced mouse wheel injection on a dedicated worker thread.

Touch deltas are converted to sub-notch wheel units and accumulated in a
fractional accumulator. A worker thread sends integer wheel steps through
SendInput at about 100 Hz, with the same decay curve for the momentum glide.
This keeps scrolling off NVDA's main thread and avoids UIA provider latency.
"""

import ctypes
import threading
import time
from ctypes import wintypes

INPUT_MOUSE = 0
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x01000

FRAME_INTERVAL = 0.010
WHEEL_DELTA_UNITS = 120.0

#: Chromium-based applications scroll 100 CSS pixels per 120-unit wheel notch.
CONTENT_PIXELS_PER_WHEEL_UNIT = 100.0 / 120.0


class MOUSEINPUT(ctypes.Structure):
	_fields_ = [
		("dx", wintypes.LONG),
		("dy", wintypes.LONG),
		("mouseData", wintypes.DWORD),
		("dwFlags", wintypes.DWORD),
		("time", wintypes.DWORD),
		("dwExtraInfo", ctypes.c_void_p),
	]


class INPUTUNION(ctypes.Union):
	_fields_ = [("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
	_anonymous_ = ("u",)
	_fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]


def loadUser32():
	try:
		user32 = ctypes.WinDLL("user32", use_last_error=True)
		sendInput = user32.SendInput
		sendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
		sendInput.restype = ctypes.c_uint
		return user32, sendInput
	except Exception:
		return None, None


_USER32, _SEND_INPUT = loadUser32()


def available():
	return _SEND_INPUT is not None


def wheelUnitsForPixels(deltaPixels, isVertical=True, scrollGain=1.0):
	"""Return wheel units that scroll one content pixel per finger pixel."""
	units = float(deltaPixels) * float(scrollGain) / CONTENT_PIXELS_PER_WHEEL_UNIT
	return units if isVertical else -units


def splitWheelDelta(accumulator, delta):
	"""Split a fractional wheel delta into an integer step and remainder."""
	value = float(accumulator) + float(delta)
	step = int(value)
	return step, value - step


def buildGlideSteps(totalUnits, durationMs, frameIntervalMs=FRAME_INTERVAL * 1000.0, decay=1.8):
	total = float(totalUnits)
	if total == 0:
		return []
	steps = max(1, int(round(float(durationMs) / float(frameIntervalMs))))
	weights = [(1.0 - index / steps) ** decay for index in range(steps)]
	weightSum = sum(weights)
	if weightSum <= 0:
		weights = [1.0]
		weightSum = 1.0
	return [total * weight / weightSum for weight in weights]


def sendWheel(delta, isVertical):
	if not delta or _SEND_INPUT is None:
		return False
	inp = INPUT()
	inp.type = INPUT_MOUSE
	inp.mi.dwFlags = MOUSEEVENTF_WHEEL if isVertical else MOUSEEVENTF_HWHEEL
	inp.mi.mouseData = ctypes.c_uint32(int(delta) & 0xFFFFFFFF).value
	if _SEND_INPUT(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
		return False
	return True


class WheelInjector:
	def __init__(self):
		self.available = available()
		self.enabled = self.available
		self.failed = False
		self.lastError = ""
		self._lock = threading.Lock()
		self._cond = threading.Condition(self._lock)
		self._thread = None
		self._stop = False
		self._active = False
		self._dragging = False
		self._pending = {True: 0.0, False: 0.0}
		self._accum = {True: 0.0, False: 0.0}
		self._glideSteps = []
		self._glideIndex = 0
		self._glideVertical = True
		self.frames = 0
		self.errors = 0
		self.glides = 0
		self.units = 0

	def enabledFor(self, configEnabled):
		return self.enabled and configEnabled and not self.failed

	def begin(self):
		with self._cond:
			self._active = True
			self._dragging = True
			self._pending = {True: 0.0, False: 0.0}
			self._accum = {True: 0.0, False: 0.0}
			self._glideSteps = []
			self._glideIndex = 0
			self.frames = 0
			self.errors = 0
			self.glides = 0
			self.units = 0
			self._ensureWorkerLocked()
			self._cond.notify_all()

	def followUnits(self, units, isVertical):
		with self._cond:
			if not self._dragging:
				return
			self._pending[isVertical] = self._pending.get(isVertical, 0.0) + float(units)

	def lift(self, glideUnits=0.0, durationMs=0.0, isVertical=True):
		with self._cond:
			self._dragging = False
			self._glideVertical = isVertical
			if glideUnits:
				self._glideSteps = buildGlideSteps(glideUnits, durationMs)
				self._glideIndex = 0
				self.glides += 1
			self._cond.notify_all()

	def cancel(self):
		with self._cond:
			self._active = False
			self._dragging = False
			self._pending = {True: 0.0, False: 0.0}
			self._accum = {True: 0.0, False: 0.0}
			self._glideSteps = []
			self._glideIndex = 0
			self._cond.notify_all()

	def terminate(self):
		self.cancel()
		with self._cond:
			self._stop = True
			self._cond.notify_all()
		if self._thread is not None:
			self._thread.join(timeout=1.0)

	def stats(self):
		with self._lock:
			return {
				"frames": self.frames,
				"errors": self.errors,
				"glides": self.glides,
				"units": self.units,
				"error": self.lastError,
			}

	def _ensureWorkerLocked(self):
		if self._thread is not None and self._thread.is_alive():
			return
		self._stop = False
		self._thread = threading.Thread(
			target=self._run,
			name="NaturalScrolling-wheel",
			daemon=True,
		)
		self._thread.start()

	def _emitPendingLocked(self, isVertical, final=False):
		value = self._pending.get(isVertical, 0.0)
		if not value and not self._accum.get(isVertical, 0.0):
			return
		step, remainder = splitWheelDelta(self._accum.get(isVertical, 0.0), value)
		self._pending[isVertical] = 0.0
		if final and step == 0 and abs(value) >= 0.5:
			step = 1 if value > 0 else -1
		self._accum[isVertical] = remainder
		if step and not sendWheel(step, isVertical):
			err = ctypes.get_last_error()
			self.lastError = "SendInput error %d: %s" % (err, ctypes.FormatError(err))
			self.errors += 1
			self.failed = True
			self._active = False
			self._dragging = False
			return
		if step:
			self.frames += 1
			self.units += step

	def _stepLocked(self):
		if not self._active:
			return
		if self._dragging:
			self._emitPendingLocked(True)
			self._emitPendingLocked(False)
			return
		for isVertical in (True, False):
			if self._pending.get(isVertical):
				self._emitPendingLocked(isVertical)
		if self._glideIndex < len(self._glideSteps):
			step = self._glideSteps[self._glideIndex]
			self._glideIndex += 1
			stepInt, rem = splitWheelDelta(self._accum[self._glideVertical], step)
			if stepInt:
				if not sendWheel(stepInt, self._glideVertical):
					err = ctypes.get_last_error()
					self.lastError = "SendInput error %d: %s" % (err, ctypes.FormatError(err))
					self.errors += 1
					self.failed = True
					self._active = False
					return
				self.frames += 1
				self.units += stepInt
			self._accum[self._glideVertical] = rem
			return
		if self._dragging:
			return
		self._emitPendingLocked(True, final=True)
		self._emitPendingLocked(False, final=True)
		if not self.failed:
			self._active = False

	def _run(self):
		winmm = None
		try:
			winmm = ctypes.WinDLL("winmm", use_last_error=True)
			winmm.timeBeginPeriod(1)
		except Exception:
			winmm = None
		try:
			while True:
				with self._cond:
					while not self._stop and not self._active:
						self._cond.wait()
					if self._stop:
						return
				started = time.perf_counter()
				deadline = started + FRAME_INTERVAL
				with self._cond:
					if not self._stop and self._active:
						try:
							self._stepLocked()
						except Exception as error:
							self.lastError = "%s: %s" % (type(error).__name__, error)
							self.errors += 1
							self.failed = True
							self._active = False
				with self._cond:
					while not self._stop and self._active:
						remaining = deadline - time.perf_counter()
						if remaining <= 0:
							break
						self._cond.wait(remaining)
		finally:
			if winmm is not None:
				try:
					winmm.timeEndPeriod(1)
				except Exception:
					pass
