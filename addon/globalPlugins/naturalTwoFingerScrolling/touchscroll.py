# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: native touch-drag scrolling backend helpers.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Helpers for the native touch injection scroll backend."""

import ctypes
import os
from ctypes import wintypes

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOUCH_POINT_SEPARATION = 80.0

_user32 = None
_kernel32 = None


def loadLibraries():
	global _user32, _kernel32
	if _user32 is not None:
		return True
	try:
		_user32 = ctypes.WinDLL("user32", use_last_error=True)
		_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
		_user32.GetForegroundWindow.restype = wintypes.HWND
		_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
		_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
		_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
		_kernel32.OpenProcess.restype = wintypes.HANDLE
		_kernel32.QueryFullProcessImageNameW.argtypes = [
			wintypes.HANDLE,
			wintypes.DWORD,
			wintypes.LPWSTR,
			ctypes.POINTER(wintypes.DWORD),
		]
		_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
		_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
		_kernel32.CloseHandle.restype = wintypes.BOOL
		return True
	except Exception:
		_user32 = None
		_kernel32 = None
		return False


def foregroundProcessName():
	if not loadLibraries():
		return ""
	try:
		hwnd = _user32.GetForegroundWindow()
		if not hwnd:
			return ""
		pid = wintypes.DWORD()
		_user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
		if not pid.value:
			return ""
		handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
		if not handle:
			return ""
		try:
			buffer = ctypes.create_unicode_buffer(1024)
			size = wintypes.DWORD(len(buffer))
			if not _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
				return ""
			return os.path.basename(buffer.value).lower()
		finally:
			_kernel32.CloseHandle(handle)
	except Exception:
		return ""


def screenSize():
	if not loadLibraries():
		return 1920, 1080
	try:
		return int(_user32.GetSystemMetrics(0)), int(_user32.GetSystemMetrics(1))
	except Exception:
		return 1920, 1080


def contactsForPoint(x, y, separation=TOUCH_POINT_SEPARATION):
	half = float(separation) / 2.0
	return [(float(x) - half, float(y)), (float(x) + half, float(y))]


def moveContacts(contacts, deltaX, deltaY, screenWidth=1920, screenHeight=1080):
	moved = []
	for x, y in contacts:
		nx = max(0.0, min(float(screenWidth) - 1.0, x + float(deltaX)))
		ny = max(0.0, min(float(screenHeight) - 1.0, y + float(deltaY)))
		moved.append((nx, ny))
	return moved
