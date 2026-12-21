# -*- coding: UTF-8 -*-
# Windows touch injection for native pinch zoom in the Natural 2-finger
# scrolling add-on. This module has no NVDA imports so it can be tested
# standalone.

import ctypes
import time
from ctypes import wintypes

PT_TOUCH = 2

POINTER_FLAG_INRANGE = 0x00000002
POINTER_FLAG_INCONTACT = 0x00000004
POINTER_FLAG_CANCELED = 0x00008000
POINTER_FLAG_DOWN = 0x00010000
POINTER_FLAG_UPDATE = 0x00020000
POINTER_FLAG_UP = 0x00040000

TOUCH_FLAG_NONE = 0
TOUCH_MASK_CONTACTAREA = 0x00000001
TOUCH_MASK_PRESSURE = 0x00000004
TOUCH_FEEDBACK_NONE = 0x3

ERROR_NOT_READY = 21

_CONTACT_RADIUS = 2


class _POINT(ctypes.Structure):
	_fields_ = [
		("x", ctypes.c_int32),
		("y", ctypes.c_int32),
	]


class _RECT(ctypes.Structure):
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
		("ptPixelLocation", _POINT),
		("ptHimetricLocation", _POINT),
		("ptPixelLocationRaw", _POINT),
		("ptHimetricLocationRaw", _POINT),
		("dwTime", ctypes.c_uint32),
		("historyCount", ctypes.c_uint32),
		("InputData", ctypes.c_int32),
		("dwKeyStates", ctypes.c_uint32),
		("PerformanceCount", ctypes.c_uint64),
		("ButtonChangeType", ctypes.c_int32),
	]


class POINTER_TOUCH_INFO(ctypes.Structure):
	_fields_ = [
		("pointerInfo", POINTER_INFO),
		("touchFlags", ctypes.c_uint32),
		("touchMask", ctypes.c_uint32),
		("rcContact", _RECT),
		("rcContactRaw", _RECT),
		("orientation", ctypes.c_uint32),
		("pressure", ctypes.c_uint32),
	]


_user32 = None


def _getUser32():
	global _user32
	if _user32 is None:
		loader = getattr(ctypes, "WinDLL", ctypes.CDLL)
		_user32 = loader("user32", use_last_error=True)
		_user32.InitializeTouchInjection.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
		_user32.InitializeTouchInjection.restype = wintypes.BOOL
		_user32.InjectTouchInput.argtypes = [
			ctypes.c_uint32,
			ctypes.POINTER(POINTER_TOUCH_INFO),
		]
		_user32.InjectTouchInput.restype = wintypes.BOOL
	return _user32


def buildContacts(points, flags):
	"""Build a two-contact POINTER_TOUCH_INFO array for the given points."""
	contacts = (POINTER_TOUCH_INFO * 2)()
	for index, point in enumerate(points[:2]):
		x = int(point[0])
		y = int(point[1])
		contact = contacts[index]
		info = contact.pointerInfo
		info.pointerType = PT_TOUCH
		info.pointerId = index
		info.pointerFlags = flags
		info.ptPixelLocation.x = x
		info.ptPixelLocation.y = y
		contact.touchFlags = TOUCH_FLAG_NONE
		contact.touchMask = TOUCH_MASK_CONTACTAREA | TOUCH_MASK_PRESSURE
		contact.rcContact.left = x - _CONTACT_RADIUS
		contact.rcContact.right = x + _CONTACT_RADIUS
		contact.rcContact.top = y - _CONTACT_RADIUS
		contact.rcContact.bottom = y + _CONTACT_RADIUS
		contact.orientation = 0
		contact.pressure = 512
	return contacts


class TouchInjector:
	"""Injects a two-finger touch sequence through Windows touch injection."""

	def __init__(self):
		self._initialized = False
		self._active = False
		self._lastPoints = []
		self.lastError = 0
		self.retries = 0

	def initialize(self):
		if self._initialized:
			return True
		try:
			user32 = _getUser32()
			if not user32.InitializeTouchInjection(2, TOUCH_FEEDBACK_NONE):
				self.lastError = ctypes.get_last_error()
				return False
		except Exception:
			self.lastError = -1
			return False
		self._initialized = True
		return True

	def _inject(self, points, flags):
		if not self._initialized and not self.initialize():
			return False
		try:
			contacts = buildContacts(points, flags)
			user32 = _getUser32()
			for _attempt in range(4):
				if user32.InjectTouchInput(2, contacts):
					return True
				self.lastError = ctypes.get_last_error()
				if self.lastError != ERROR_NOT_READY:
					return False
				self.retries += 1
				time.sleep(0.001)
		except Exception:
			self.lastError = -1
			return False
		return False

	def down(self, points):
		if self._active:
			self.up()
		points = [(int(point[0]), int(point[1])) for point in points[:2]]
		if len(points) != 2:
			return False
		flags = POINTER_FLAG_DOWN | POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT
		if not self._inject(points, flags):
			return False
		self._active = True
		self._lastPoints = points
		return True

	def move(self, points):
		if not self._active:
			return False
		points = [(int(point[0]), int(point[1])) for point in points[:2]]
		if len(points) != 2:
			return False
		flags = POINTER_FLAG_UPDATE | POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT
		if not self._inject(points, flags):
			return False
		self._lastPoints = points
		return True

	def up(self):
		if not self._active:
			return True
		points = list(self._lastPoints)
		self._active = False
		self._lastPoints = []
		return self._inject(points, POINTER_FLAG_UP)

	def cancel(self):
		if not self._active:
			return True
		points = list(self._lastPoints)
		self._active = False
		self._lastPoints = []
		return self._inject(points, POINTER_FLAG_UP | POINTER_FLAG_CANCELED)

	@property
	def active(self):
		return self._active
