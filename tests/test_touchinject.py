# -*- coding: UTF-8 -*-
"""Structure layout checks for Windows touch injection."""

import ctypes
import importlib.util
import pathlib

MODULE_PATH = (
	pathlib.Path(__file__).resolve().parents[1]
	/ "addon"
	/ "globalPlugins"
	/ "naturalTwoFingerScrolling"
	/ "touchinject.py"
)

spec = importlib.util.spec_from_file_location("touchinject", MODULE_PATH)
touchinject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(touchinject)


def test_pointer_info_size():
	if ctypes.sizeof(ctypes.c_void_p) == 8:
		assert ctypes.sizeof(touchinject.POINTER_INFO) == 96


def test_pointer_touch_info_size():
	if ctypes.sizeof(ctypes.c_void_p) == 8:
		assert ctypes.sizeof(touchinject.POINTER_TOUCH_INFO) == 144


def test_build_contacts_sets_two_touch_points():
	contacts = touchinject.buildContacts(
		[(100, 200), (300, 400)],
		touchinject.POINTER_FLAG_DOWN | touchinject.POINTER_FLAG_INRANGE | touchinject.POINTER_FLAG_INCONTACT,
	)
	assert len(contacts) == 2
	assert contacts[0].pointerInfo.pointerType == touchinject.PT_TOUCH
	assert contacts[0].pointerInfo.pointerId == 0
	assert contacts[1].pointerInfo.pointerId == 1
	assert contacts[0].pointerInfo.ptPixelLocation.x == 100
	assert contacts[0].pointerInfo.ptPixelLocation.y == 200
	assert contacts[1].pointerInfo.ptPixelLocation.x == 300
	assert contacts[1].pointerInfo.ptPixelLocation.y == 400
	assert contacts[0].rcContact.right - contacts[0].rcContact.left == 4
	assert contacts[1].pressure == 512
