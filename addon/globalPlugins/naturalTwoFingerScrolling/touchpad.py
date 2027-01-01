# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: synthetic precision touchpad backend.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Synthetic Windows precision touchpad scrolling.

Uses CreateSyntheticPointerDevice2 and InjectSyntheticPointerInput with
PT_TOUCHPAD, so Windows' own precision touchpad pipeline scrolls the window
under the mouse pointer. Injection runs on its own worker thread at about
100 Hz, independent of NVDA's main thread.
"""

import ctypes
import math
import threading
import time
from ctypes import wintypes

PT_TOUCHPAD = 5
POINTER_FEEDBACK_NONE = 3
SDCO_PHYSICAL_SIZE = 0x1
SDCO_TOUCHPAD_GESTURE_ONLY = 0x2
POINTER_FLAG_INRANGE = 0x00000002
POINTER_FLAG_INCONTACT = 0x00000004
POINTER_FLAG_CONFIDENCE = 0x00004000

DEVICE_WIDTH = 10000
DEVICE_HEIGHT = 6000
FRAME_INTERVAL = 0.010
FRAME_TIME_STEP_MS = 10
REFRESH_INTERVAL = 0.050
CONTACT_MARGIN = 400

#: Himetric touchpad movement that produces one standard 120-unit wheel notch
#: on this calibration. 375 himetric is 3.75 mm, measured against a
#: Tk window receiving wheel messages on Windows 11.
HIMETRIC_PER_NOTCH = 375.0
HIMETRIC_PER_PIXEL = HIMETRIC_PER_NOTCH / 55.0


class POINT(ctypes.Structure):
	_fields_ = [("x", ctypes.c_int32), ("y", ctypes.c_int32)]


class RECT(ctypes.Structure):
	_fields_ = [
		("left", ctypes.c_int32),
		("top", ctypes.c_int32),
		("right", ctypes.c_int32),
		("bottom", ctypes.c_int32),
	]


class POINTER_INFO(ctypes.Structure):
	_fields_ = [
		("pointerType", ctypes.c_uint32),
		("pointerId", ctypes.c_uint32),
		("frameId", ctypes.c_uint32),
		("pointerFlags", ctypes.c_uint32),
		("sourceDevice", ctypes.c_void_p),
		("hwndTarget", ctypes.c_void_p),
		("ptPixelLocation", POINT),
		("ptHimetricLocation", POINT),
		("ptPixelLocationRaw", POINT),
		("ptHimetricLocationRaw", POINT),
		("dwTime", ctypes.c_uint32),
		("historyCount", ctypes.c_uint32),
		("InputData", ctypes.c_int32),
		("dwKeyStates", ctypes.c_uint32),
		("PerformanceCount", ctypes.c_uint64),
		("ButtonChangeType", ctypes.c_uint32),
	]


class POINTER_TOUCH_INFO(ctypes.Structure):
	_fields_ = [
		("pointerInfo", POINTER_INFO),
		("touchFlags", ctypes.c_uint32),
		("touchMask", ctypes.c_uint32),
		("rcContact", RECT),
		("rcContactRaw", RECT),
		("orientation", ctypes.c_uint32),
		("pressure", ctypes.c_uint32),
	]


class POINTER_PEN_INFO(ctypes.Structure):
	_fields_ = [
		("pointerInfo", POINTER_INFO),
		("penFlags", ctypes.c_uint32),
		("penMask", ctypes.c_uint32),
		("pressure", ctypes.c_uint32),
		("rotation", ctypes.c_uint32),
		("tiltX", ctypes.c_int32),
		("tiltY", ctypes.c_int32),
	]


class POINTER_TYPE_INFO(ctypes.Structure):
	class _U(ctypes.Union):
		_fields_ = [
			("pointerInfo", POINTER_INFO),
			("touchInfo", POINTER_TOUCH_INFO),
			("penInfo", POINTER_PEN_INFO),
		]

	_anonymous_ = ("u",)
	_fields_ = [("type", ctypes.c_uint32), ("u", _U)]


class SYNTHETIC_DEVICE_CREATION_PARAMS(ctypes.Structure):
	_fields_ = [
		("pointerType", ctypes.c_uint32),
		("maxCount", ctypes.c_uint32),
		("feedbackMode", ctypes.c_uint32),
		("hMonitor", ctypes.c_void_p),
		("deviceWidth", ctypes.c_uint32),
		("deviceHeight", ctypes.c_uint32),
		("options", ctypes.c_uint32),
	]


def loadUser32():
	try:
		user32 = ctypes.WinDLL("user32", use_last_error=True)
		create = user32.CreateSyntheticPointerDevice2
		create.argtypes = [ctypes.POINTER(SYNTHETIC_DEVICE_CREATION_PARAMS)]
		create.restype = ctypes.c_void_p
		inject = user32.InjectSyntheticPointerInput
		inject.argtypes = [ctypes.c_void_p, ctypes.POINTER(POINTER_TYPE_INFO), ctypes.c_uint32]
		inject.restype = wintypes.BOOL
		destroy = user32.DestroySyntheticPointerDevice
		destroy.argtypes = [ctypes.c_void_p]
		destroy.restype = None
		return user32, create, inject, destroy
	except Exception:
		return None, None, None, None


_USER32, _CREATE, _INJECT, _DESTROY = loadUser32()


def available():
	return _CREATE is not None and _INJECT is not None and _DESTROY is not None


def himetricForPixels(deltaPixels, pixelsPerTick=55.0):
	pixels = max(1.0, float(pixelsPerTick))
	return float(deltaPixels) * HIMETRIC_PER_NOTCH / pixels


def startContacts(deltaX, deltaY):
	"""Return two touchpad contact points with room in the movement direction."""
	vertical = abs(deltaY) >= abs(deltaX)
	if vertical:
		x0 = 3000
		x1 = 7000
		y = DEVICE_HEIGHT - CONTACT_MARGIN if deltaY < 0 else CONTACT_MARGIN
		return ((x0, y), (x1, y))
	spacing = 2000
	y = DEVICE_HEIGHT // 2
	if deltaX < 0:
		right = DEVICE_WIDTH - CONTACT_MARGIN
		return ((right - spacing, y), (right, y))
	return ((CONTACT_MARGIN, y), (CONTACT_MARGIN + spacing, y))


def buildGlideSteps(totalHimetric, durationMs, frameIntervalMs=FRAME_INTERVAL * 1000.0, decay=1.8):
	"""Split a total himetric glide distance into decaying frame steps."""
	total = float(totalHimetric)
	if total == 0:
		return []
	steps = max(1, int(round(float(durationMs) / float(frameIntervalMs))))
	weights = [(1.0 - index / steps) ** decay for index in range(steps)]
	weightSum = sum(weights)
	if weightSum <= 0:
		weights = [1.0]
		weightSum = 1.0
	return [total * weight / weightSum for weight in weights]


class TouchpadInjector:
	"""Inject two-finger precision touchpad pans on a worker thread."""

	def __init__(self):
		self.available = available()
		self.enabled = self.available
		self.failed = False
		self.lastError = ""
		self._device = None
		self._lock = threading.Lock()
		self._cond = threading.Condition(self._lock)
		self._thread = None
		self._stop = False
		self._active = False
		self._dragging = False
		self._contacts = None
		self._pendingX = 0.0
		self._pendingY = 0.0
		self._glideSteps = []
		self._glideIndex = 0
		self._glideVertical = True
		self._lastInject = 0.0
		self._frameTime = 1
		self._frameTime = 1
		self.frames = 0
		self.errors = 0
		self.clamped = 0
		self.glides = 0

	def enabledFor(self, configEnabled):
		return self.enabled and configEnabled and not self.failed

	def begin(self):
		with self._cond:
			if self._contacts is not None:
				self._injectRelease(self._contacts)
			self._active = True
			self._dragging = True
			self._contacts = None
			self._pendingX = 0.0
			self._pendingY = 0.0
			self._glideSteps = []
			self._glideIndex = 0
			self.frames = 0
			self.errors = 0
			self.clamped = 0
			self.glides = 0
			self._lastInject = 0.0
			self._frameTime = 1
			self._ensureWorkerLocked()
			self._cond.notify_all()

	def followPixels(self, deltaPixels, isVertical, pixelsPerTick=55.0):
		himetric = himetricForPixels(deltaPixels, pixelsPerTick)
		with self._cond:
			if not self._dragging:
				return
			if isVertical:
				self._pendingY += himetric
			else:
				self._pendingX += himetric

	def lift(self, glideHimetric=0.0, durationMs=0.0, isVertical=True):
		with self._cond:
			self._dragging = False
			self._glideVertical = isVertical
			if glideHimetric:
				self._glideSteps = buildGlideSteps(glideHimetric, durationMs)
				self._glideIndex = 0
				self.glides += 1
			self._cond.notify_all()

	def cancel(self):
		with self._cond:
			self._active = False
			self._dragging = False
			self._pendingX = 0.0
			self._pendingY = 0.0
			self._glideSteps = []
			self._glideIndex = 0
			contacts = self._contacts
			self._contacts = None
			if contacts is not None:
				self._injectRelease(contacts)
			self._cond.notify_all()

	def terminate(self):
		with self._cond:
			self._stop = True
			self._active = False
			contacts = self._contacts
			self._contacts = None
			if contacts is not None:
				self._injectRelease(contacts)
			self._cond.notify_all()
			device = self._device
			self._device = None
		if self._thread is not None:
			self._thread.join(timeout=1.0)
		if device and _DESTROY is not None:
			try:
				_DESTROY(device)
			except Exception:
				pass

	def stats(self):
		with self._lock:
			return {
				"frames": self.frames,
				"errors": self.errors,
				"clamped": self.clamped,
				"glides": self.glides,
				"error": self.lastError,
			}

	def _ensureWorkerLocked(self):
		if self._thread is not None and self._thread.is_alive():
			return
		self._stop = False
		self._thread = threading.Thread(
			target=self._run,
			name="NaturalScrolling-touchpad",
			daemon=True,
		)
		self._thread.start()

	def _ensureDevice(self):
		if self._device is not None:
			return True
		if not self.available:
			return False
		params = SYNTHETIC_DEVICE_CREATION_PARAMS()
		params.pointerType = PT_TOUCHPAD
		params.maxCount = 5
		params.feedbackMode = POINTER_FEEDBACK_NONE
		params.hMonitor = None
		params.deviceWidth = DEVICE_WIDTH
		params.deviceHeight = DEVICE_HEIGHT
		params.options = SDCO_PHYSICAL_SIZE | SDCO_TOUCHPAD_GESTURE_ONLY
		device = _CREATE(ctypes.byref(params))
		if not device:
			err = ctypes.get_last_error()
			self.lastError = "CreateSyntheticPointerDevice2 error %d: %s" % (err, ctypes.FormatError(err))
			self.errors += 1
			self.failed = True
			return False
		self._device = device
		return True

	def _buildContacts(self, points, flags, frameTime):
		contacts = (POINTER_TYPE_INFO * 2)()
		for index, (x, y) in enumerate(points):
			info = contacts[index]
			info.type = PT_TOUCHPAD
			pointer = info.touchInfo.pointerInfo
			pointer.pointerType = PT_TOUCHPAD
			pointer.pointerId = index
			pointer.pointerFlags = flags
			pointer.dwTime = frameTime
			pointer.ptHimetricLocation.x = int(x)
			pointer.ptHimetricLocation.y = int(y)
			info.touchInfo.touchMask = 0
		return contacts

	def _injectFrame(self, points, flags=POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_CONFIDENCE):
		if not self._ensureDevice():
			return False
		try:
			contacts = self._buildContacts(points, flags, self._frameTime)
			self._frameTime += FRAME_TIME_STEP_MS
			if not _INJECT(self._device, contacts, 2):
				err = ctypes.get_last_error()
				self.lastError = "InjectSyntheticPointerInput error %d: %s" % (err, ctypes.FormatError(err))
				self.errors += 1
				self.failed = True
				return False
			self.frames += 1
			self._lastInject = time.perf_counter()
			return True
		except Exception as error:
			self.lastError = "%s: %s" % (type(error).__name__, error)
			self.errors += 1
			self.failed = True
			return False

	def _injectRelease(self, points):
		if self._device is None:
			return
		try:
			contacts = self._buildContacts(points, POINTER_FLAG_CONFIDENCE, self._frameTime)
			self._frameTime += FRAME_TIME_STEP_MS
			if not _INJECT(self._device, contacts, 2):
				err = ctypes.get_last_error()
				self.lastError = "InjectSyntheticPointerInput release error %d: %s" % (
					err,
					ctypes.FormatError(err),
				)
				self.errors += 1
				self.failed = True
		except Exception as error:
			self.lastError = "%s: %s" % (type(error).__name__, error)
			self.errors += 1
			self.failed = True

	def _moveContacts(self, points, deltaX, deltaY):
		moved = []
		for x, y in points:
			nx = x + deltaX
			ny = y + deltaY
			if nx < 0 or nx > DEVICE_WIDTH or ny < 0 or ny > DEVICE_HEIGHT:
				self.clamped += 1
			nx = max(0.0, min(float(DEVICE_WIDTH), nx))
			ny = max(0.0, min(float(DEVICE_HEIGHT), ny))
			moved.append((nx, ny))
		return tuple(moved)

	def _stepLocked(self):
		if not self._active:
			return
		dx = self._pendingX
		dy = self._pendingY
		hasPending = abs(dx) >= 1e-9 or abs(dy) >= 1e-9
		if hasPending:
			self._pendingX = 0.0
			self._pendingY = 0.0
		if self._dragging:
			if self._contacts is None:
				if not hasPending:
					return
				self._contacts = self._moveContacts(startContacts(dx, dy), dx, dy)
			elif hasPending:
				self._contacts = self._moveContacts(self._contacts, dx, dy)
			elif time.perf_counter() - self._lastInject < REFRESH_INTERVAL:
				return
			if not self._injectFrame(self._contacts):
				self._active = False
				self._dragging = False
				self._contacts = None
			return
		if hasPending:
			if self._contacts is None:
				self._contacts = self._moveContacts(startContacts(dx, dy), dx, dy)
			else:
				self._contacts = self._moveContacts(self._contacts, dx, dy)
			if not self._injectFrame(self._contacts):
				self._active = False
				self._glideSteps = []
				self._contacts = None
				return
			return
		if self._glideIndex < len(self._glideSteps):
			if self._contacts is None:
				total = sum(self._glideSteps[self._glideIndex:])
				self._contacts = startContacts(
					0.0 if self._glideVertical else total,
					total if self._glideVertical else 0.0,
				)
			step = self._glideSteps[self._glideIndex]
			self._glideIndex += 1
			if self._glideVertical:
				self._contacts = self._moveContacts(self._contacts, 0.0, step)
			else:
				self._contacts = self._moveContacts(self._contacts, step, 0.0)
			if not self._injectFrame(self._contacts):
				self._active = False
				self._glideSteps = []
				self._contacts = None
			return
		contacts = self._contacts
		self._contacts = None
		self._active = False
		if contacts is not None:
			self._injectRelease(contacts)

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
							self._dragging = False
							self._contacts = None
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
