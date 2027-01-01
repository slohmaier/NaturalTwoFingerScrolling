# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: momentum scrolling for touch screens in NVDA.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

import html
import time

import addonHandler

addonHandler.initTranslation()

import api
import config
import core
import globalPluginHandler
import gui
import gui.guiHelper
import gui.message
import inputCore
import mouseHandler
import tones
import touchHandler
import touchTracker
import ui
import winUser
import wx
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel
from logHandler import log
from scriptHandler import script
from utils import security
from utils.security import objectBelowLockScreenAndWindowsIsLocked

from . import bindings
from . import follow
from . import indicator
from . import momentum
from . import touchhook
from . import touchinject
from . import touchpad
from . import touchscroll
from . import wheel

ADDON_SECTION = "naturalTwoFingerScrolling"

#: Configuration defaults and validation rules for this add-on.
CONFIG_SPEC = {
	"direction": "option('natural', 'traditional', default='natural')",
	"speed": "integer(20, 400, default=100)",
	"maxTicks": "integer(1, 30, default=15)",
	"pointer": "option('keep', 'restore', 'off', default='keep')",
	"fullNotches": "boolean(default=False)",
	"follow": "boolean(default=True)",
	"followPixelsPerTick": "integer(20, 200, default=55)",
	"horizontal": "boolean(default=True)",
	"horizontalInvert": "boolean(default=False)",
	"scrollIndicator": "boolean(default=True)",
	"pinchZoom": "boolean(default=True)",
	"touchpadBackend": "boolean(default=False)",
	"touchScrollBackend": "boolean(default=False)",
	"wheelWorker": "boolean(default=True)",
	"scrollGain": "float(0.25, 4.0, default=1.0)",
	"hideInputGesturesWarning": "boolean(default=False)",
	# Retained for profiles created by 0.4.0 and 0.5.0; no longer used.
	"shownFirstRunNotice": "boolean(default=False)",
	"nativePinch": "boolean(default=True)",
	"zoomFullNotches": "boolean(default=False)",
}

#: Translation context for the script category, matches NVDA's built-in one.
SCRCAT_TOUCH = _("Touch screen")

_DIRECTION_KEYS = ("natural", "traditional")
_POINTER_KEYS = ("keep", "restore", "off")

#: Fixed amount of wheel ticks for sequential two-finger flicks, where no
#: reliable velocity is available.
_SEQUENTIAL_TICKS = 4.0

#: Touch modes the add-on binds its gestures in.
_MODES = ("text", "object", "browse")

#: Sequential two-finger gestures whose second flick points down.
_SEQUENTIAL_END_DOWN = tuple(
	"ts(%s):2finger_%s" % (mode, action)
	for mode in _MODES
	for action in ("flickupthendown", "flickrightthendown", "flickleftthendown")
)

#: Sequential two-finger gestures whose second flick points up.
_SEQUENTIAL_END_UP = tuple(
	"ts(%s):2finger_%s" % (mode, action)
	for mode in _MODES
	for action in ("flickdownthenup", "flickrightthenup", "flickleftthenup")
)

#: Sequential two-finger gestures whose second flick points left.
_SEQUENTIAL_END_LEFT = tuple(
	"ts(%s):2finger_%s" % (mode, action)
	for mode in _MODES
	for action in ("flickupthenleft", "flickdownthenleft", "flickrightthenleft")
)

#: Sequential two-finger gestures whose second flick points right.
_SEQUENTIAL_END_RIGHT = tuple(
	"ts(%s):2finger_%s" % (mode, action)
	for mode in _MODES
	for action in ("flickupthenright", "flickdownthenright", "flickleftthenright")
)

#: Fallback flick bindings used only when the touch hook is not installed.
_FALLBACK_SCROLL_GESTURES = (
	tuple(
		"ts(%s):2finger_%s" % (mode, action)
		for mode in _MODES
		for action in ("flickUp", "flickDown", "flickLeft", "flickRight")
	)
	+ _SEQUENTIAL_END_DOWN
	+ _SEQUENTIAL_END_UP
	+ _SEQUENTIAL_END_LEFT
	+ _SEQUENTIAL_END_RIGHT
)


UIA_PERCENT_STEP = 0.04


def _uiaModule():
	try:
		from comInterfaces import UIAutomationClient as UIA

		return UIA
	except ImportError:
		try:
			from comtypes.gen import UIAutomationClient as UIA

			return UIA
		except ImportError:
			return None


def _scrollPatternFromElement(element):
	UIA = _uiaModule()
	if UIA is None:
		return None
	try:
		pattern = element.GetCurrentPattern(UIA.UIA_ScrollPatternId)
	except Exception:
		return None
	if not pattern:
		return None
	try:
		return pattern.QueryInterface(UIA.IUIAutomationScrollPattern)
	except Exception:
		return None


def _scrollAxisInfo(scrollPattern, isVertical):
	try:
		if isVertical:
			scrollable = bool(scrollPattern.CurrentVerticallyScrollable)
			percent = scrollPattern.CurrentVerticalScrollPercent
			viewSize = scrollPattern.CurrentVerticalViewSize
		else:
			scrollable = bool(scrollPattern.CurrentHorizontallyScrollable)
			percent = scrollPattern.CurrentHorizontalScrollPercent
			viewSize = scrollPattern.CurrentHorizontalViewSize
	except Exception:
		return None
	if not scrollable or percent is None or percent < 0 or percent > 100:
		return None
	try:
		viewSize = float(viewSize)
	except (TypeError, ValueError):
		viewSize = 0.0
	if viewSize < 0:
		viewSize = 0.0
	return {
		"percent": float(percent),
		"viewSize": viewSize,
		"pending": 0.0,
		"percentPerNotch": momentum.DEFAULT_PERCENT_PER_NOTCH,
	}


def _scrollPercentFromElement(element, isVertical):
	"""Return the scroll position of a UIA element in percent, or None."""
	scrollPattern = _scrollPatternFromElement(element)
	if scrollPattern is None:
		return None
	info = _scrollAxisInfo(scrollPattern, isVertical)
	if info is None:
		return None
	return info["percent"]


def _rectFromValue(value):
	if value is None:
		return None
	if hasattr(value, "width") and hasattr(value, "height"):
		try:
			left = float(getattr(value, "left", 0))
			top = float(getattr(value, "top", 0))
			return left, top, float(value.width), float(value.height)
		except Exception:
			return None
	if hasattr(value, "right") and hasattr(value, "bottom"):
		try:
			return (
				float(value.left),
				float(value.top),
				float(value.right - value.left),
				float(value.bottom - value.top),
			)
		except Exception:
			return None
	try:
		values = list(value)
		if len(values) == 1 and hasattr(values[0], "__iter__"):
			values = list(values[0])
		if len(values) >= 4:
			return float(values[0]), float(values[1]), float(values[2]), float(values[3])
	except Exception:
		pass
	return None


def _elementRect(element, cached=False):
	UIA = _uiaModule()
	if UIA is None:
		return None
	try:
		getter = element.GetCachedPropertyValue if cached else element.GetCurrentPropertyValue
		value = getter(UIA.UIA_BoundingRectanglePropertyId)
	except Exception:
		return None
	return _rectFromValue(value)


def _call(obj, names, *args):
	for name in names:
		method = getattr(obj, name, None)
		if method is not None:
			return method(*args)
	raise AttributeError(names[0])


def _findScrollContainerInTree(windowHandle, x, y):
	try:
		import UIAHandler

		UIA = _uiaModule()
		if UIA is None or not windowHandle:
			return None
		handler = UIAHandler.handler
		client = handler.clientObject
		cache = _call(handler.baseCacheRequest, ("Clone", "clone"))
		for propertyId in (UIA.UIA_BoundingRectanglePropertyId, UIA.UIA_ControlTypePropertyId):
			try:
				_call(cache, ("AddProperty", "addProperty"), propertyId)
			except Exception:
				pass
		root = _call(
			client,
			("ElementFromHandleBuildCache", "elementFromHandleBuildCache"),
			windowHandle,
			cache,
		)
		if not root:
			return None
		condition = _call(client, ("CreateTrueCondition", "createTrueCondition"))
		array = _call(
			root,
			("FindAllBuildCache", "findAllBuildCache"),
			UIAHandler.TreeScope_Subtree,
			condition,
			cache,
		)
		count = getattr(array, "Length", None)
		if count is None:
			count = getattr(array, "length", 0)
		best = None
		for index in range(int(count or 0)):
			try:
				element = _call(array, ("GetElement", "getElement"), index)
				rect = _elementRect(element, cached=True)
				if rect is None:
					continue
				left, top, width, height = rect
				if width <= 0 or height <= 0:
					continue
				if x < left or x > left + width or y < top or y > top + height:
					continue
				scrollPattern = _scrollPatternFromElement(element)
				if scrollPattern is None:
					continue
				vertical = _scrollAxisInfo(scrollPattern, True)
				horizontal = _scrollAxisInfo(scrollPattern, False)
				if vertical is None and horizontal is None:
					continue
				area = width * height
				if best is None or area < best[0]:
					best = (
						area,
						element,
						scrollPattern,
						vertical,
						horizontal,
						width,
						height,
						rect,
					)
			except Exception:
				continue
		return best
	except Exception:
		log.debug("NaturalScrolling: UIA tree scroll lookup failed", exc_info=True)
		return None


def _fingerVelocity(gesture):
	"""Return the averaged (vx, vy) velocity of the fingers in pixels per second."""
	vx = vy = 0.0
	count = 0
	for tracker in gesture.tracker.iterAllRawSingleTouchTrackers():
		try:
			trackerVx, trackerVy = tracker.getVelocity()
		except Exception:
			log.debugWarning("Could not read finger velocity", exc_info=True)
			continue
		vx += trackerVx
		vy += trackerVy
		count += 1
	if not count:
		return 0.0, 0.0
	return vx / count, vy / count


class WarningDialog(gui.message.HtmlMessageDialog):
	"""Non-modal HTML warning dialog browseable with NVDA."""

	_DEFAULT_WEBVIEW_SIZE = (700, 480)

	def __init__(self, parent, document, onOpen=None, onHide=None):
		self._onOpenCallback = onOpen
		self._onHideCallback = onHide
		self._hideCheckBox = None
		openButton = gui.message.Button(
			id=gui.message.ReturnCode.CUSTOM_1,
			label=_("&Open Input Gestures"),
			callback=self._onOpen,
			closesDialog=True,
		)
		super().__init__(
			parent,
			document,
			title=_("Natural 2-finger scrolling"),
			buttons=(openButton, gui.message.DefaultButton.CLOSE),
		)

	def _addContents(self, contentsSizer):
		# Translators: Check box in the startup gesture warning dialog.
		self._hideCheckBox = wx.CheckBox(self, label=_("Don't show this warning again"))
		contentsSizer.addItem(self._hideCheckBox)

	def _saveHideIfChecked(self):
		if self._hideCheckBox is not None and self._hideCheckBox.GetValue():
			if self._onHideCallback is not None:
				self._onHideCallback()

	def _onOpen(self, payload=None):
		self._saveHideIfChecked()
		if self._onOpenCallback is not None:
			wx.CallAfter(self._onOpenCallback)

	def _onCloseEvent(self, evt):
		self._saveHideIfChecked()
		super()._onCloseEvent(evt)


class NaturalScrollingPanel(SettingsPanel):
	# Translators: Title of the settings category for this add-on.
	title = _("Natural 2-finger scrolling")

	def makeSettings(self, sizer):
		settings = config.conf[ADDON_SECTION]
		helper = gui.guiHelper.BoxSizerHelper(self, sizer=sizer)

		# Translators: Label for the scroll direction choice.
		directionLabel = _("Scroll direction:")
		self._directionChoices = [
			# Translators: Direction option, matching phone and tablet behaviour.
			_("Natural (flick up scrolls forward)"),
			# Translators: Direction option, matching the traditional desktop direction.
			_("Traditional (flick down scrolls forward)"),
		]
		self.directionChoice = helper.addLabeledControl(
			directionLabel,
			wx.Choice,
			choices=self._directionChoices,
		)
		self.directionChoice.SetSelection(_DIRECTION_KEYS.index(settings["direction"]))

		# Translators: Label for the speed spin control.
		speedLabel = _("Scroll speed in percent:")
		self.speedControl = helper.addLabeledControl(
			speedLabel,
			wx.SpinCtrl,
			min=20,
			max=400,
			initial=settings["speed"],
		)

		# Translators: Label for the pointer behaviour choice.
		pointerLabel = _("Pointer behaviour:")
		self._pointerChoices = [
			# Translators: Move the mouse pointer to the touch point and leave it there.
			_("Move to the touch point and keep it there"),
			# Translators: Move the mouse pointer to the touch point, then restore it.
			_("Move to the touch point, restore the pointer afterwards"),
			# Translators: Do not move the mouse pointer at all.
			_("Do not move the pointer"),
		]
		self.pointerChoice = helper.addLabeledControl(
			pointerLabel,
			wx.Choice,
			choices=self._pointerChoices,
		)
		self.pointerChoice.SetSelection(_POINTER_KEYS.index(settings["pointer"]))

		# Translators: Check box for applications that ignore partial wheel scrolling.
		self.fullNotchesCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Send only full wheel notches (for applications that ignore partial scrolling)"),
			),
		)
		self.fullNotchesCheckBox.SetValue(settings["fullNotches"])

		# Translators: Check box to enable live following of the fingers.
		self.followCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Content follows the two fingers while they move"),
			),
		)
		self.followCheckBox.SetValue(settings["follow"])

		# Translators: Label for the follow sensitivity spin control.
		followLabel = _("Pixels per wheel tick while following:")
		self.followPixelsControl = helper.addLabeledControl(
			followLabel,
			wx.SpinCtrl,
			min=20,
			max=200,
			initial=settings["followPixelsPerTick"],
		)

		# Translators: Check box to enable sideways scrolling with two fingers.
		self.horizontalCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Also scroll sideways with two fingers"),
			),
		)
		self.horizontalCheckBox.SetValue(settings["horizontal"])

		# Translators: Check box to reverse the sideways scrolling direction.
		self.horizontalInvertCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Reverse the sideways scrolling direction"),
			),
		)
		self.horizontalInvertCheckBox.SetValue(settings["horizontalInvert"])

		# Translators: Check box to play a tone while scrolling whose pitch reflects the scroll position.
		self.scrollIndicatorCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Play a scroll position tone while scrolling"),
			),
		)
		self.scrollIndicatorCheckBox.SetValue(settings["scrollIndicator"])

		# Translators: Check box to hide the startup warning about taken-over touch gestures.
		self.hideInputGesturesWarningCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Do not show the startup warning about taken-over touch gestures"),
			),
		)
		self.hideInputGesturesWarningCheckBox.SetValue(settings["hideInputGesturesWarning"])

		# Translators: Check box to zoom with a two-finger pinch.
		self.pinchZoomCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Zoom with a two-finger pinch"),
			),
		)
		self.pinchZoomCheckBox.SetValue(settings["pinchZoom"])

	def onSave(self):
		settings = config.conf[ADDON_SECTION]
		settings["direction"] = _DIRECTION_KEYS[self.directionChoice.GetSelection()]
		settings["speed"] = self.speedControl.GetValue()
		settings["pointer"] = _POINTER_KEYS[self.pointerChoice.GetSelection()]
		settings["fullNotches"] = self.fullNotchesCheckBox.GetValue()
		settings["follow"] = self.followCheckBox.GetValue()
		settings["followPixelsPerTick"] = self.followPixelsControl.GetValue()
		settings["horizontal"] = self.horizontalCheckBox.GetValue()
		settings["horizontalInvert"] = self.horizontalInvertCheckBox.GetValue()
		settings["scrollIndicator"] = self.scrollIndicatorCheckBox.GetValue()
		settings["hideInputGesturesWarning"] = self.hideInputGesturesWarningCheckBox.GetValue()
		settings["pinchZoom"] = self.pinchZoomCheckBox.GetValue()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def __init__(self):
		super().__init__()
		config.conf.spec[ADDON_SECTION] = CONFIG_SPEC
		self._generation = 0
		self._steps = []
		self._stepIndex = 0
		self._pendingDelta = 0.0
		self._sign = 0
		self._isVertical = True
		self._fullNotches = False
		self._restorePosition = None
		self._touchReleasedForLock = False
		self._lockPollGeneration = 0
		self._scrollPoint = None
		self._uiaPattern = None
		self._uiaAxes = {}
		self._uiaPrepared = False
		self._uiaBackendLogged = False
		self._pointerMovedForSession = False
		self._scrollContainerCache = {}
		self._indicatorLastPlayed = 0.0
		self._indicatorLastPercent = None
		self._indicatorToken = 0
		self._twoFingerStartTime = 0.0
		self._twoFingerOrigin = (0.0, 0.0)
		self._sessionDiag = None
		self._currentSession = None
		self._glideSession = None
		self._touchpad = touchpad.TouchpadInjector()
		if self._touchpad.available:
			log.info("NaturalScrolling: precision touchpad backend available")
		self._wheel = wheel.WheelInjector()
		if self._wheel.available:
			log.info("NaturalScrolling: wheel worker backend available")
		self._touchScroll = touchinject.TouchInjector()
		self._hook = touchhook.TouchHook(
			isEnabled=lambda: config.conf[ADDON_SECTION]["follow"],
			getPixelsPerTick=lambda: config.conf[ADDON_SECTION]["followPixelsPerTick"],
			getHorizontalSign=self._horizontalSign,
			isPinchZoomEnabled=lambda: config.conf[ADDON_SECTION]["pinchZoom"],
			onDown=self._onTouchDown,
			onStart=self._onTouchStart,
			onLift=self._onTouchLift,
			onScrollDelta=self._onFollowScroll,
			onTaps=self._onTaps,
			onMove=self._onFollowMove,
		)
		if self._hook.install():
			for gesture in _FALLBACK_SCROLL_GESTURES:
				try:
					self.removeGestureBinding(gesture)
				except LookupError:
					pass
		security.post_sessionLockStateChanged.register(self._onSessionLockStateChanged)
		inputCore.decide_executeGesture.register(self._onGesture)
		NVDASettingsDialog.categoryClasses.append(NaturalScrollingPanel)
		core.callLater(2500, self._checkSwallowedBindings)

	def terminate(self):
		security.post_sessionLockStateChanged.unregister(self._onSessionLockStateChanged)
		if self._hook is not None:
			self._hook.terminate()
			self._hook = None
		if self._touchpad is not None:
			self._touchpad.terminate()
			self._touchpad = None
		if self._wheel is not None:
			self._wheel.terminate()
			self._wheel = None
		if self._touchScroll is not None:
			self._touchScroll.cancel()
			self._touchScroll = None
		inputCore.decide_executeGesture.unregister(self._onGesture)
		self._cancelAnimation()
		try:
			NVDASettingsDialog.categoryClasses.remove(NaturalScrollingPanel)
		except ValueError:
			pass
		super().terminate()

	def _openInputGestures(self):
		try:
			wx.CallAfter(gui.mainFrame.onInputGesturesCommand, None)
		except Exception:
			log.exception("NaturalScrolling: could not open Input Gestures")

	def _hideWarning(self):
		try:
			config.conf[ADDON_SECTION]["hideInputGesturesWarning"] = True
			config.conf.save()
		except Exception:
			log.exception("NaturalScrolling: could not save warning preference")

	def _findSwallowedBindings(self):
		settings = config.conf[ADDON_SECTION]
		names = bindings.swallowedGestureNames(
			follow=settings["follow"],
			horizontal=settings["horizontal"],
			pinchZoom=settings["pinchZoom"],
		)
		if not names:
			return []
		try:
			mappings = inputCore.manager.getAllGestureMappings()
		except Exception:
			log.debugWarning("NaturalScrolling: could not read gesture mappings", exc_info=True)
			return []
		ownModule = __name__
		bound = []
		for category, commands in mappings.items():
			for commandName, info in commands.items():
				try:
					if info.cls.__module__ == ownModule:
						continue
				except Exception:
					pass
				label = "%s (%s)" % (commandName, category)
				for gesture in getattr(info, "gestures", ()):
					bound.append((gesture, label))
		return bindings.findConflicts(bound, names)

	def _gestureDescription(self, identifier):
		try:
			source, action = inputCore.getDisplayTextForGestureIdentifier(identifier)
			return "%s (%s)" % (action, source)
		except Exception:
			return identifier

	def _checkSwallowedBindings(self):
		if self._hook is None or config.conf[ADDON_SECTION]["hideInputGesturesWarning"]:
			return
		try:
			conflicts = self._findSwallowedBindings()
			if not conflicts:
				return
			log.info(
				"NaturalScrolling: swallowed gestures bound: %s"
				% ", ".join(identifier for identifier, _commands in conflicts)
			)
			items = []
			for identifier, commands in conflicts:
				items.append(
					"<li><strong>%s</strong>: %s</li>"
					% (
						html.escape(self._gestureDescription(identifier)),
						html.escape(", ".join(commands)),
					)
				)
			# Translators: HTML heading of the startup gesture warning dialog.
			heading = html.escape(_("Natural 2-finger scrolling"))
			# Translators: HTML paragraph in the startup gesture warning dialog.
			intro = html.escape(
				_(
					"Natural 2-finger scrolling takes over two-finger flicks and taps while content "
					"follows the fingers. Some quick scrolls can look like a flick. The gestures below "
					"are also bound to NVDA commands, so those commands will not run from touch while "
					"the add-on handles the gesture."
				)
			)
			# Translators: HTML paragraph label before the conflicting gesture list.
			listLabel = html.escape(
				_("Touch gestures taken over by the add-on that are also bound in NVDA:")
			)
			# Translators: HTML paragraph with the suggested remapping.
			remap = html.escape(
				_(
					"Suggested remapping in Input Gestures: move review mode next and previous to "
					"three-finger flick up and down, and word navigation to three-finger flick left "
					"and right. Check for conflicts with other add-ons such as Enhanced Touch Gestures."
				)
			)
			# Translators: HTML paragraph in the suggested remapping section.
			remapLabel = html.escape(_("Suggested remapping"))
			document = (
				"<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>%s</title></head><body>"
				"<h1>%s</h1><p>%s</p><h2>%s</h2><ul>%s</ul><h2>%s</h2><p>%s</p>"
				"</body></html>"
				% (heading, heading, intro, listLabel, "".join(items), remapLabel, remap)
			)
			parent = gui.mainFrame if gui.mainFrame else None
			self._warningDialog = WarningDialog(
				parent,
				document,
				onOpen=self._openInputGestures,
				onHide=self._hideWarning,
			)
			self._warningDialog.Bind(wx.EVT_CLOSE, self._onWarningClosed)
			self._warningDialog.Show()
		except Exception:
			log.debugWarning("NaturalScrolling: could not check gesture bindings", exc_info=True)

	def _onWarningClosed(self, event):
		self._warningDialog = None
		event.Skip()

	def _onSessionLockStateChanged(self, isNowLocked):
		"""Release touch while the session is locked and restore it afterwards.

		Windows needs the touch to show the sign-in screen and the PIN pad, so
		NVDA gives it up for the locked period. No speech is available on the
		lock screen in this configuration, by design.
		"""
		try:
			if self._hook is not None:
				self._hook.cancelInjection()
			if self._touchpad is not None:
				self._touchpad.cancel()
			if self._wheel is not None:
				self._wheel.cancel()
			if self._touchScroll is not None:
				self._touchScroll.cancel()
			self._cancelAnimation()
			if isNowLocked:
				if touchHandler.handler is not None and config.conf["touch"]["enabled"]:
					touchHandler.setTouchSupport(False)
					self._touchReleasedForLock = True
					log.info("NaturalScrolling: touch released while the session is locked")
			elif self._touchReleasedForLock:
				self._touchReleasedForLock = False
				if touchHandler.handler is None and config.conf["touch"]["enabled"]:
					touchHandler.setTouchSupport(True)
					log.info("NaturalScrolling: touch restored after unlock")
		except Exception:
			log.exception("NaturalScrolling: could not change touch support on session lock")

	def _onGesture(self, gesture):
		# Touch hovers fire right after the fingers lift and must not stop the
		# glide. Keyboard input and taps do.
		if isinstance(gesture, touchHandler.TouchInputGesture):
			action = gesture.tracker.action
			if action not in (touchHandler.TouchAction.TAP, touchHandler.TouchAction.TAP_AND_HOLD):
				return True
		if self._touchpad is not None:
			self._touchpad.cancel()
		if self._wheel is not None:
			self._wheel.cancel()
		if self._touchScroll is not None:
			self._touchScroll.cancel()
		self._cancelAnimation()
		return True

	def _cancelAnimation(self):
		self._generation += 1
		self._indicatorToken += 1
		self._steps = []
		self._restorePointer()

	def _resetIndicator(self, x, y):
		self._scrollPoint = (int(x), int(y))
		self._indicatorLastPlayed = 0.0
		self._indicatorLastPercent = None
		self._indicatorToken += 1

	def _onFollowScroll(self, wheelDelta, isVertical):
		# Called from the touch thread for each scroll delta while following.
		session = self._currentSession
		if session is None or getattr(session, "backend", "legacy") != "legacy":
			return
		if session.add(wheelDelta, isVertical):
			core.callLater(0, self._drainFollow, session)

	def _gestureDirectionSign(self, isVertical):
		settings = config.conf[ADDON_SECTION]
		if isVertical:
			return -1.0 if settings["direction"] != "natural" else 1.0
		if not settings["horizontal"]:
			return 0.0
		return -1.0 if settings["horizontalInvert"] else 1.0

	def _onFollowMove(self, delta, isVertical):
		# Called from the touch thread for each raw finger movement while scrolling.
		session = self._currentSession
		if session is None:
			return
		backend = getattr(session, "backend", "legacy")
		if backend == "legacy":
			return
		directionSign = self._gestureDirectionSign(isVertical)
		if not directionSign:
			return
		settings = config.conf[ADDON_SECTION]
		if backend == "touchpad":
			self._touchpad.followPixels(
				delta * directionSign,
				isVertical,
				settings["followPixelsPerTick"],
			)
			return
		if backend == "touch" and self._touchScroll is not None:
			contacts = getattr(session, "touchContacts", None)
			if contacts is None:
				return
			width, height = getattr(session, "screenSize", (1920, 1080))
			if isVertical:
				dx, dy = 0.0, delta * directionSign
			else:
				dx, dy = delta * directionSign, 0.0
			contacts = touchscroll.moveContacts(contacts, dx, dy, width, height)
			session.touchContacts = contacts
			self._touchScroll.move(contacts)
			return
		if backend == "wheel" and self._wheel is not None:
			units = wheel.wheelUnitsForPixels(
				delta,
				isVertical=isVertical,
				scrollGain=settings["scrollGain"],
			)
			self._wheel.followUnits(units * directionSign, isVertical)

	def _resetUiaBackend(self):
		self._uiaPattern = None
		self._uiaAxes = {}
		self._uiaPrepared = False

	def _objectExtent(self, obj):
		width = height = 0.0
		try:
			location = getattr(obj, "location", None)
			if location is not None:
				width = float(getattr(location, "width", 0) or 0)
				height = float(getattr(location, "height", 0) or 0)
		except Exception:
			pass
		if width <= 0 or height <= 0:
			try:
				width = float(getattr(obj, "width", 0) or 0)
				height = float(getattr(obj, "height", 0) or 0)
			except Exception:
				pass
		return width, height

	def _applyScrollBackend(self, scrollPattern, vertical, horizontal, width, height, x, y):
		if vertical is not None:
			vertical["percentPerNotch"] = momentum.percentPerNotch(vertical["viewSize"], height)
		if horizontal is not None:
			horizontal["percentPerNotch"] = momentum.percentPerNotch(horizontal["viewSize"], width)
		self._uiaPattern = scrollPattern
		self._uiaAxes = {}
		if vertical is not None:
			self._uiaAxes["vertical"] = vertical
		if horizontal is not None:
			self._uiaAxes["horizontal"] = horizontal
		diag = self._sessionDiag
		if diag is not None:
			diag["backend"] = "uia"
			diag["vertical"] = vertical is not None
			diag["horizontal"] = horizontal is not None
			if vertical is not None:
				diag["notchY"] = vertical["percentPerNotch"]
				diag["startY"] = vertical["percent"]
				rangePixels = momentum.scrollableRange(vertical["viewSize"], height)
				if rangePixels is not None:
					diag["rangeY"] = rangePixels
					diag["contentY"] = height + rangePixels
					diag["pxPerNotchY"] = rangePixels * vertical["percentPerNotch"] / 100.0
			if horizontal is not None:
				diag["notchX"] = horizontal["percentPerNotch"]
				diag["startX"] = horizontal["percent"]
				rangePixels = momentum.scrollableRange(horizontal["viewSize"], width)
				if rangePixels is not None:
					diag["rangeX"] = rangePixels
					diag["contentX"] = width + rangePixels
					diag["pxPerNotchX"] = rangePixels * horizontal["percentPerNotch"] / 100.0
		if not self._uiaBackendLogged:
			self._uiaBackendLogged = True
			log.info("NaturalScrolling: UIA scroll backend active pointer=(%d,%d)" % (x, y))

	def _scrollBackendFromCacheOrTree(self, x, y):
		try:
			windowHandle = winUser.getForegroundWindow()
		except Exception:
			windowHandle = 0
		cached = self._scrollContainerCache.get(windowHandle) if windowHandle else None
		rect = None
		if cached is not None:
			rect = _elementRect(cached.get("element"))
			if rect is None:
				rect = cached.get("rect")
			if rect is None:
				self._scrollContainerCache.pop(windowHandle, None)
				cached = None
			else:
				left, top, width, height = rect
				cached["rect"] = rect
				cached["width"] = width
				cached["height"] = height
				if (
					width <= 0
					or height <= 0
					or x < left
					or x > left + width
					or y < top
					or y > top + height
				):
					cached = None
		if cached is not None:
			pattern = cached["pattern"]
			vertical = _scrollAxisInfo(pattern, True)
			horizontal = _scrollAxisInfo(pattern, False)
			if vertical is not None or horizontal is not None:
				return (
					pattern,
					vertical,
					horizontal,
					cached["width"],
					cached["height"],
					"cache",
					windowHandle,
					rect,
				)
			self._scrollContainerCache.pop(windowHandle, None)
		if not windowHandle:
			return None
		found = _findScrollContainerInTree(windowHandle, x, y)
		if not found:
			return None
		(
			_area,
			element,
			scrollPattern,
			vertical,
			horizontal,
			width,
			height,
			rect,
		) = found
		if len(self._scrollContainerCache) >= 8:
			self._scrollContainerCache.clear()
		self._scrollContainerCache[windowHandle] = {
			"element": element,
			"pattern": scrollPattern,
			"rect": rect,
			"width": width,
			"height": height,
		}
		return scrollPattern, vertical, horizontal, width, height, "tree", windowHandle, rect

	def _prepareScrollBackend(self, x, y):
		self._uiaPattern = None
		self._uiaAxes = {}
		self._uiaPrepared = True
		self._pointerMovedForSession = False
		scrollPattern = None
		vertical = None
		horizontal = None
		width = height = 0.0
		source = ""
		windowHandle = 0
		rect = None
		try:
			windowHandle = winUser.getForegroundWindow()
		except Exception:
			windowHandle = 0
		try:
			obj = api.getDesktopObject().objectFromPoint(int(x), int(y))
		except Exception:
			log.debugWarning("NaturalScrolling: could not get the object at the touch point", exc_info=True)
			obj = None
		diag = self._sessionDiag
		if diag is not None:
			diag["objectAtPoint"] = obj is not None
		while obj is not None:
			try:
				element = getattr(obj, "UIAElement", None)
				if element is not None:
					candidate = _scrollPatternFromElement(element)
					if candidate is not None:
						candidateVertical = _scrollAxisInfo(candidate, True)
						candidateHorizontal = _scrollAxisInfo(candidate, False)
						if candidateVertical is not None or candidateHorizontal is not None:
							scrollPattern = candidate
							vertical = candidateVertical
							horizontal = candidateHorizontal
							width, height = self._objectExtent(obj)
							source = "object-chain"
							rect = _elementRect(element)
							break
				obj = obj.parent
			except Exception:
				log.debug("NaturalScrolling: UIA scroll lookup failed", exc_info=True)
				obj = None
				break
		if scrollPattern is None or (vertical is None and horizontal is None):
			backend = self._scrollBackendFromCacheOrTree(x, y)
			if backend is not None:
				scrollPattern, vertical, horizontal, width, height, source, windowHandle, rect = backend
		if diag is not None:
			diag["source"] = source or "no-scrollpattern"
			diag["window"] = windowHandle
			diag["rect"] = rect
			if scrollPattern is None or (vertical is None and horizontal is None):
				diag["backend"] = "wheel"
		if scrollPattern is None or (vertical is None and horizontal is None):
			return
		self._applyScrollBackend(scrollPattern, vertical, horizontal, width, height, x, y)

	def _recordUiaTiming(self, diag, elapsedMs):
		if diag is None:
			return
		diag["uiaTimed"] = diag.get("uiaTimed", 0) + 1
		diag["uiaMsTotal"] = diag.get("uiaMsTotal", 0.0) + elapsedMs
		diag["uiaMsMax"] = max(diag.get("uiaMsMax", 0.0), elapsedMs)

	def _uiaScrollBy(self, wheelDelta, isVertical):
		diag = self._sessionDiag
		if not wheelDelta or self._uiaPattern is None:
			return False
		axisName = "vertical" if isVertical else "horizontal"
		axis = self._uiaAxes.get(axisName)
		if axis is None:
			if diag is not None:
				diag["uiaNoAxis"] = diag.get("uiaNoAxis", 0) + 1
			return False
		if diag is not None:
			diag["uiaCalls"] = diag.get("uiaCalls", 0) + 1
		notch = axis.get("percentPerNotch") or momentum.DEFAULT_PERCENT_PER_NOTCH
		try:
			delta = float(wheelDelta) / momentum.WHEEL_DELTA_UNITS * notch
		except (TypeError, ValueError):
			return False
		if isVertical:
			delta = -delta
		pending = axis.get("pending", 0.0) + delta
		if abs(pending) < UIA_PERCENT_STEP:
			axis["pending"] = pending
			return True
		current = axis["percent"]
		rawTarget = current + pending
		target = max(0.0, min(100.0, rawTarget))
		if diag is not None:
			key = "Y" if isVertical else "X"
			diag["current" + key] = current
			diag["target" + key] = target
			if abs(rawTarget - target) > 1e-9:
				diag["clamp" + key] = diag.get("clamp" + key, 0) + 1
		if abs(target - current) < 1e-4:
			if diag is not None:
				key = "Y" if isVertical else "X"
				diag["boundary" + key] = diag.get("boundary" + key, 0) + 1
			axis["pending"] = 0.0
			return True
		started = time.perf_counter()
		try:
			if isVertical:
				self._uiaPattern.SetScrollPercent(-1.0, target)
			else:
				self._uiaPattern.SetScrollPercent(target, -1.0)
		except Exception as error:
			self._recordUiaTiming(diag, (time.perf_counter() - started) * 1000.0)
			log.debug("NaturalScrolling: UIA scroll failed, falling back to wheel", exc_info=True)
			if diag is not None:
				diag["uiaFailed"] = diag.get("uiaFailed", 0) + 1
				diag["uiaError"] = "%s: %s" % (type(error).__name__, error)
				if not diag.get("uiaErrorLogged"):
					diag["uiaErrorLogged"] = True
					log.info(
						"NaturalScrolling: UIA SetScrollPercent failed (%s); falling back to wheel"
						% diag["uiaError"],
					)
			self._uiaPattern = None
			self._uiaAxes = {}
			return False
		self._recordUiaTiming(diag, (time.perf_counter() - started) * 1000.0)
		if diag is not None:
			key = "Y" if isVertical else "X"
			diag["ok" + key] = diag.get("ok" + key, 0) + 1
		axis["percent"] = target
		axis["pending"] = 0.0
		return True

	def _performScroll(self, wheelDelta, isVertical):
		wheelDelta = int(wheelDelta)
		if not wheelDelta:
			return True
		if self._uiaScrollBy(wheelDelta, isVertical):
			return True
		diag = self._sessionDiag
		if diag is not None:
			diag["wheelCalls"] = diag.get("wheelCalls", 0) + 1
		try:
			mouseHandler.scrollMouseWheel(wheelDelta, isVertical=isVertical)
			return True
		except Exception:
			if diag is not None:
				diag["wheelErrors"] = diag.get("wheelErrors", 0) + 1
			log.exception("NaturalScrolling: could not send a wheel event")
			return False

	def _ensurePointerForWheel(self, point=None):
		if self._uiaPattern is not None or self._pointerMovedForSession:
			return
		if point is None:
			point = self._scrollPoint
		if point is None:
			return
		self._movePointer(point[0], point[1])
		self._pointerMovedForSession = True

	def _prepareFollowScroll(self, x, y):
		if not self._uiaPrepared:
			self._resetUiaBackend()
			self._prepareScrollBackend(x, y)
		self._ensurePointerForWheel((x, y))

	def _prepareSessionFollow(self, session):
		self._sessionDiag = session.diag
		self._prepareFollowScroll(session.x, session.y)

	def _processFollowItems(self, session, items):
		for wheelDelta, isVertical in items:
			self._prepareFollowScroll(session.x, session.y)
			self._performScroll(wheelDelta, isVertical)
			if config.conf[ADDON_SECTION]["scrollIndicator"]:
				self._indicatorTick(isVertical)

	def _drainFollow(self, session):
		self._sessionDiag = session.diag
		items = session.take()
		if items:
			self._processFollowItems(session, items)
		if session.shouldReschedule():
			core.callLater(0, self._drainFollow, session)

	def _scrollPercentAt(self, isVertical):
		if self._uiaPattern is not None:
			axis = self._uiaAxes.get("vertical" if isVertical else "horizontal")
			if axis is not None:
				percent = axis.get("percent")
				if percent is not None and 0 <= percent <= 100:
					return float(percent)
		point = self._scrollPoint
		if point is None:
			return None
		try:
			obj = api.getDesktopObject().objectFromPoint(point[0], point[1])
		except Exception:
			log.debugWarning("NaturalScrolling: could not get the object at the touch point", exc_info=True)
			return None
		while obj is not None:
			try:
				element = getattr(obj, "UIAElement", None)
				if element is not None:
					percent = _scrollPercentFromElement(element, isVertical)
					if percent is not None:
						return percent
				obj = obj.parent
			except Exception:
				log.debug("NaturalScrolling: scroll position lookup failed", exc_info=True)
				return None
		return None

	def _playIndicatorTone(self, percent):
		try:
			minHz = config.conf["presentation"]["progressBarUpdates"]["beepMinHZ"]
		except Exception:
			minHz = indicator.PROGRESS_BEEP_MIN_HZ
		try:
			tones.beep(indicator.frequencyForPercent(percent, minHz=minHz), indicator.DURATION_MS)
			log.debug("NaturalScrolling: indicator tone at %.1f percent" % percent)
			return True
		except Exception:
			log.debugWarning("NaturalScrolling: could not play the indicator tone", exc_info=True)
			return False

	def _indicatorTick(self, isVertical, force=False):
		point = self._scrollPoint
		if point is None:
			return
		if not config.conf[ADDON_SECTION]["scrollIndicator"]:
			return
		now = time.monotonic()
		if not force and (now - self._indicatorLastPlayed) * 1000.0 < indicator.MIN_INTERVAL_MS:
			return
		percent = self._scrollPercentAt(isVertical)
		if percent is None:
			return
		if self._indicatorLastPercent is not None and abs(percent - self._indicatorLastPercent) < 0.01:
			return
		self._indicatorToken += 1
		if self._playIndicatorTone(percent):
			self._indicatorLastPercent = percent
			self._indicatorLastPlayed = time.monotonic()

	def _scheduleFinalIndicator(self, isVertical):
		if self._scrollPoint is None:
			return
		if not config.conf[ADDON_SECTION]["scrollIndicator"]:
			return
		self._indicatorToken += 1
		token = self._indicatorToken
		elapsedMs = (time.monotonic() - self._indicatorLastPlayed) * 1000.0
		delayMs = max(0, int(indicator.MIN_INTERVAL_MS - elapsedMs))
		core.callLater(delayMs, self._finalIndicator, token, isVertical)

	def _finalIndicator(self, token, isVertical):
		if token != self._indicatorToken:
			return
		self._indicatorTick(isVertical, force=True)

	def _horizontalSign(self):
		"""Return 0 when sideways scrolling is off, else the direction sign."""
		settings = config.conf[ADDON_SECTION]
		if not settings["horizontal"]:
			return 0
		return -1 if settings["horizontalInvert"] else 1

	def _restorePointer(self):
		if self._restorePosition is None:
			return
		position, self._restorePosition = self._restorePosition, None
		try:
			winUser.setCursorPos(*position)
		except Exception:
			log.debugWarning("Could not restore the mouse pointer", exc_info=True)

	def _movePointer(self, x, y, diag=None):
		settings = config.conf[ADDON_SECTION]
		if settings["pointer"] == "off":
			return False
		try:
			oldPosition = winUser.getCursorPos()
			winUser.setCursorPos(x, y)
		except Exception:
			log.debugWarning("Could not move the mouse pointer", exc_info=True)
			return False
		if settings["pointer"] == "restore" and self._restorePosition is None:
			self._restorePosition = oldPosition
		if diag is None:
			diag = self._sessionDiag
		if diag is not None:
			diag["pointerMoved"] = True
		return True

	def _nudgePointer(self):
		diag = self._sessionDiag
		if config.conf[ADDON_SECTION]["pointer"] == "off":
			if diag is not None:
				diag["nudge"] = "off"
			return False
		try:
			x, y = winUser.getCursorPos()
			winUser.setCursorPos(x + 1, y)
			time.sleep(0.03)
			winUser.setCursorPos(x, y)
			time.sleep(0.02)
		except Exception:
			log.debugWarning("Could not nudge the mouse pointer", exc_info=True)
			if diag is not None:
				diag["nudge"] = "error"
			return False
		if diag is not None:
			diag["nudge"] = "ok"
		return True

	def _resetSessionDiag(self, x, y):
		return {
			"x": int(x),
			"y": int(y),
			"backend": "wheel",
			"source": "",
			"window": 0,
			"rect": None,
			"objectAtPoint": None,
			"vertical": False,
			"horizontal": False,
			"notchY": None,
			"notchX": None,
			"rangeY": None,
			"rangeX": None,
			"contentY": None,
			"contentX": None,
			"pxPerNotchY": None,
			"pxPerNotchX": None,
			"startY": None,
			"startX": None,
			"currentY": None,
			"targetY": None,
			"currentX": None,
			"targetX": None,
			"okY": 0,
			"okX": 0,
			"clampY": 0,
			"clampX": 0,
			"boundaryY": 0,
			"boundaryX": 0,
			"uiaCalls": 0,
			"uiaFailed": 0,
			"uiaNoAxis": 0,
			"wheelCalls": 0,
			"wheelErrors": 0,
			"uiaTimed": 0,
			"uiaMsTotal": 0.0,
			"uiaMsMax": 0.0,
			"pointerMoved": False,
			"nudge": "",
		}

	def _logSessionDiag(self, phase, session=None):
		if session is not None:
			diag = session.diag
			received, coalesced, drains = session.stats()
			if diag is not None:
				diag["followReceived"] = received
				diag["followCoalesced"] = coalesced
				diag["followDrains"] = drains
		else:
			diag = self._sessionDiag
		if diag is None:
			return
		rect = diag.get("rect")
		if rect:
			rectText = "%d,%d %dx%d" % (
				int(rect[0]),
				int(rect[1]),
				int(rect[2]),
				int(rect[3]),
			)
		else:
			rectText = "none"

		def opt(value, pattern):
			return pattern % value if value is not None else "?"

		parts = [
			"NaturalScrolling: session %s pointer=(%d,%d) backend=%s source=%s object=%s"
			% (
				phase,
				diag["x"],
				diag["y"],
				diag.get("backend", "wheel"),
				diag.get("source") or "none",
				diag.get("objectAtPoint"),
			),
			"window=%s rect=%s axes=V:%s H:%s notch=V:%s H:%s"
			% (
				diag.get("window"),
				rectText,
				diag.get("vertical"),
				diag.get("horizontal"),
				opt(diag.get("notchY"), "%.2f"),
				opt(diag.get("notchX"), "%.2f"),
			),
			"pixelsY=range:%s content:%s px/notch:%s pixelsX=range:%s content:%s px/notch:%s"
			% (
				opt(diag.get("rangeY"), "%.0f"),
				opt(diag.get("contentY"), "%.0f"),
				opt(diag.get("pxPerNotchY"), "%.0f"),
				opt(diag.get("rangeX"), "%.0f"),
				opt(diag.get("contentX"), "%.0f"),
				opt(diag.get("pxPerNotchX"), "%.0f"),
			),
			"percentY=%s->%s/%s okY=%d clampY=%d boundaryY=%d"
			% (
				opt(diag.get("startY"), "%.2f"),
				opt(diag.get("currentY"), "%.2f"),
				opt(diag.get("targetY"), "%.2f"),
				diag.get("okY", 0),
				diag.get("clampY", 0),
				diag.get("boundaryY", 0),
			),
			"percentX=%s->%s/%s okX=%d clampX=%d boundaryX=%d"
			% (
				opt(diag.get("startX"), "%.2f"),
				opt(diag.get("currentX"), "%.2f"),
				opt(diag.get("targetX"), "%.2f"),
				diag.get("okX", 0),
				diag.get("clampX", 0),
				diag.get("boundaryX", 0),
			),
			"uiaCalls=%d uiaFailed=%d uiaNoAxis=%d wheelCalls=%d wheelErrors=%d"
			% (
				diag.get("uiaCalls", 0),
				diag.get("uiaFailed", 0),
				diag.get("uiaNoAxis", 0),
				diag.get("wheelCalls", 0),
				diag.get("wheelErrors", 0),
			),
			"follow=received:%d coalesced:%d drains:%d"
			% (
				diag.get("followReceived", 0),
				diag.get("followCoalesced", 0),
				diag.get("followDrains", 0),
			),
			"uiaMs=avg:%.1f max:%.1f"
			% (
				(
					diag.get("uiaMsTotal", 0.0) / diag.get("uiaTimed", 1)
					if diag.get("uiaTimed")
					else 0.0
				),
				diag.get("uiaMsMax", 0.0),
			),
			"pointerMoved=%s nudge=%s"
			% (
				diag.get("pointerMoved"),
				diag.get("nudge") or "none",
			),
		]
		if diag.get("backend") == "touchpad" and self._touchpad is not None:
			stats = self._touchpad.stats()
			parts.append(
				"touchpad=frames:%d errors:%d clamped:%d glides:%d error:%s"
				% (
					stats.get("frames", 0),
					stats.get("errors", 0),
					stats.get("clamped", 0),
					stats.get("glides", 0),
					stats.get("error") or "none",
				)
			)
		if diag.get("backend") == "wheel" and self._wheel is not None:
			stats = self._wheel.stats()
			parts.append(
				"wheel=frames:%d errors:%d glides:%d units:%d error:%s"
				% (
					stats.get("frames", 0),
					stats.get("errors", 0),
					stats.get("glides", 0),
					stats.get("units", 0),
					stats.get("error") or "none",
				)
			)
		if diag.get("uiaError"):
			parts.append("uiaError=%s" % diag["uiaError"])
		log.info(" ".join(parts))

	def _onTouchDown(self, x, y):
		# Called from the touch thread when two fingers touch the screen.
		if self._hook is not None:
			self._hook.cancelInjection()
		self._twoFingerStartTime = time.time()
		self._twoFingerOrigin = (x, y)
		self._cancelAnimation()
		if self._touchpad is not None:
			self._touchpad.cancel()
		if self._wheel is not None:
			self._wheel.cancel()
		if self._touchScroll is not None:
			self._touchScroll.cancel()
		self._scrollPoint = None
		self._currentSession = None
		self._resetUiaBackend()
		self._pointerMovedForSession = False
		self._indicatorLastPlayed = 0.0
		self._indicatorLastPercent = None
		self._indicatorToken += 1

	def _onTouchStart(self, x, y):
		# Called from the touch thread when the gesture locks to scroll or pinch.
		self._cancelAnimation()
		self._resetIndicator(x, y)
		diag = self._resetSessionDiag(x, y)
		session = follow.FollowSession(diag, int(x), int(y))
		settings = config.conf[ADDON_SECTION]
		useTouchpad = (
			self._touchpad is not None
			and self._touchpad.enabledFor(settings["touchpadBackend"])
		)
		processName = touchscroll.foregroundProcessName()
		isOpenCode = "opencode" in processName
		useTouchScroll = (
			not useTouchpad
			and settings["touchScrollBackend"]
			and isOpenCode
			and self._touchScroll is not None
		)
		useWheelWorker = (
			not useTouchpad
			and not useTouchScroll
			and not isOpenCode
			and self._wheel is not None
			and self._wheel.enabledFor(settings["wheelWorker"])
			and not settings["fullNotches"]
		)
		if useTouchpad:
			backend = "touchpad"
		elif useTouchScroll:
			backend = "touch"
		elif useWheelWorker:
			backend = "wheel"
		else:
			backend = "legacy"
		session.backend = backend
		session.usedTouchpad = useTouchpad
		self._currentSession = session
		if backend == "touch":
			diag["backend"] = "touch"
			diag["source"] = "native-touch-injection"
			try:
				diag["window"] = winUser.getForegroundWindow()
			except Exception:
				pass
			width, height = touchscroll.screenSize()
			session.screenSize = (width, height)
			contacts = touchscroll.contactsForPoint(int(x), int(y))
			if self._touchScroll.down(contacts):
				session.touchContacts = contacts
			else:
				log.info(
					"NaturalScrolling: native touch scroll injection failed (%s)"
					% self._touchScroll.lastError
				)
				if self._wheel is not None and self._wheel.enabledFor(settings["wheelWorker"]):
					backend = "wheel"
					session.backend = backend
					diag["backend"] = "wheel"
					diag["source"] = "sendinput-worker"
					self._movePointer(int(x), int(y), diag=diag)
					self._wheel.begin()
				else:
					backend = "legacy"
					session.backend = backend
					diag["backend"] = "wheel"
					diag["source"] = "fallback-legacy"
					core.callLater(0, self._prepareSessionFollow, session)
		elif backend != "legacy":
			diag["backend"] = backend
			diag["source"] = "precision-touchpad" if backend == "touchpad" else "sendinput-worker"
			try:
				diag["window"] = winUser.getForegroundWindow()
			except Exception:
				pass
			self._movePointer(int(x), int(y), diag=diag)
			if backend == "touchpad":
				self._touchpad.begin()
			else:
				self._wheel.begin()
		else:
			core.callLater(0, self._prepareSessionFollow, session)
		log.info(
			"NaturalScrolling: follow start pointer=(%d,%d) px/tick=%d"
			% (x, y, config.conf[ADDON_SECTION]["followPixelsPerTick"]),
		)

	def _onTaps(self, events):
		for event in events:
			try:
				kind, x, y, count, startTime, endTime = event
				if kind == "tapandhold":
					action = touchTracker.TouchAction.TAP_AND_HOLD
				else:
					action = touchTracker.TouchAction.TAP
				count = max(1, min(4, int(count)))
				handler = touchHandler.handler
				mode = getattr(handler, "_curTouchMode", "object")
				mode = getattr(mode, "value", mode)
				tracker = touchTracker.MultiTouchTracker(
					action,
					int(x),
					int(y),
					startTime,
					endTime,
					numFingers=2,
					actionCount=count,
				)
				gesture = touchHandler.TouchInputGesture(None, tracker, mode)
				self._hook.sendGesture(gesture)
				prefix = ("", "double_", "triple_", "quadruple_")[count - 1]
				label = prefix + ("tap" if kind == "tap" else "tapandhold")
				log.info(
					"NaturalScrolling: gesture %s at (%d,%d) mode=%s duration=%.0fms"
					% (
						label,
						x,
						y,
						mode,
						max(0.0, (endTime - startTime) * 1000.0),
					),
				)
				log.debug(
					"NaturalScrolling: synthetic %s count=%d at (%d,%d) mode=%s"
					% (kind, count, x, y, mode),
				)
			except Exception:
				log.exception("NaturalScrolling: could not emit synthetic touch gesture")

	def _onTouchLift(self, axis, velocity):
		# Called from the touch thread when the two fingers leave the screen.
		session = self._currentSession
		self._currentSession = None
		core.callLater(0, self._startGlideFromLift, axis, velocity, session)

	def _startGlideFromLift(self, axis, velocity, session=None):
		if session is None:
			self._sessionDiag = None
		else:
			self._sessionDiag = session.diag
			self._processFollowItems(session, session.take())
		isVertical = axis != momentum.AXIS_X
		if not isVertical and not self._horizontalSign():
			self._logSessionDiag("lift-horizontal-off", session)
			self._scheduleFinalIndicator(isVertical)
			return
		backend = getattr(session, "backend", "legacy") if session is not None else "legacy"
		# A tap or a very slow release should not produce momentum.
		if abs(velocity) < momentum.FLICK_MIN_VELOCITY:
			log.debug("NaturalScrolling: lift too slow for a glide (%.0f px/s)" % abs(velocity))
			if backend == "touchpad":
				self._touchpad.lift()
				self._logSessionDiag("lift-no-glide", session)
				core.callLater(120, self._restorePointer)
				return
			if backend == "wheel":
				self._wheel.lift()
				self._logSessionDiag("lift-no-glide", session)
				core.callLater(120, self._restorePointer)
				return
			if backend == "touch":
				if self._touchScroll is not None:
					self._touchScroll.up()
				self._logSessionDiag("lift-no-glide", session)
				return
			self._logSessionDiag("lift-no-glide", session)
			self._scheduleFinalIndicator(isVertical)
			return
		settings = config.conf[ADDON_SECTION]
		totalTicks = momentum.ticksForVelocity(
			velocity,
			speedPercent=settings["speed"],
			maxTicks=settings["maxTicks"],
		)
		sign = momentum.wheelDeltaSign(velocity, isVertical=isVertical)
		if not isVertical:
			sign *= self._horizontalSign()
		name = "vertical" if isVertical else "horizontal"
		log.info(
			"NaturalScrolling: lift %s v=%.0f px/s ticks=%.2f sign=%d"
			% (name, abs(velocity), totalTicks, sign),
		)
		self._emitSyntheticFlick(axis, velocity)
		directionSign = self._gestureDirectionSign(isVertical)
		durationMs = momentum.durationForTicks(totalTicks)
		if backend == "touchpad":
			velocitySign = 1.0 if velocity >= 0 else -1.0
			glideHimetric = totalTicks * touchpad.HIMETRIC_PER_NOTCH * directionSign * velocitySign
			self._touchpad.lift(glideHimetric, durationMs, isVertical)
			self._logSessionDiag("lift-glide", session)
			core.callLater(int(durationMs) + 120, self._restorePointer)
			return
		if backend == "touch":
			if self._touchScroll is not None:
				self._touchScroll.up()
			self._logSessionDiag("lift-glide", session)
			return
		if backend == "wheel":
			velocitySign = 1.0 if velocity >= 0 else -1.0
			glideUnits = (
				totalTicks * wheel.WHEEL_DELTA_UNITS * settings["scrollGain"] * directionSign * velocitySign
			)
			self._wheel.lift(glideUnits, durationMs, isVertical)
			self._logSessionDiag("lift-glide", session)
			core.callLater(int(durationMs) + 120, self._restorePointer)
			return
		if session is not None:
			self._prepareFollowScroll(session.x, session.y)
		elif self._scrollPoint is not None:
			self._prepareFollowScroll(self._scrollPoint[0], self._scrollPoint[1])
		if self._uiaPattern is None:
			self._nudgePointer()
		self._startGlide(totalTicks, sign, isVertical, session=session)
		self._logSessionDiag("lift-glide", session)

	def _emitSyntheticFlick(self, axis, velocity):
		try:
			if axis == momentum.AXIS_X:
				action = (
					touchTracker.TouchAction.FLICK_LEFT
					if velocity < 0
					else touchTracker.TouchAction.FLICK_RIGHT
				)
			else:
				action = (
					touchTracker.TouchAction.FLICK_UP
					if velocity < 0
					else touchTracker.TouchAction.FLICK_DOWN
				)
			handler = touchHandler.handler
			mode = getattr(handler, "_curTouchMode", "object")
			mode = getattr(mode, "value", mode)
			x, y = self._twoFingerOrigin
			now = time.time()
			startTime = self._twoFingerStartTime if self._twoFingerStartTime else now
			tracker = touchTracker.MultiTouchTracker(
				action,
				int(x),
				int(y),
				startTime,
				now,
				numFingers=2,
			)
			gesture = touchHandler.TouchInputGesture(None, tracker, mode)
			self._hook.sendGesture(gesture)
			log.info(
				"NaturalScrolling: synthetic flick %s mode=%s at (%d,%d)"
				% (getattr(action, "value", action), mode, x, y),
			)
		except Exception:
			log.exception("NaturalScrolling: could not emit synthetic flick")

	def _startGlide(self, totalTicks, sign, isVertical=True, session=None):
		self._cancelAnimation()
		self._glideSession = session
		self._fullNotches = config.conf[ADDON_SECTION]["fullNotches"]
		self._sign = sign
		self._isVertical = isVertical
		durationMs = momentum.durationForTicks(totalTicks)
		self._steps = momentum.buildSteps(totalTicks, durationMs=durationMs)
		self._stepIndex = 0
		self._pendingDelta = 0.0
		self._generation += 1
		core.callLater(momentum.INTERVAL_MS, self._step, self._generation)

	def _scroll(self, gesture, flickUp, fixedTicks=None):
		settings = config.conf[ADDON_SECTION]
		_velocityX, velocityY = _fingerVelocity(gesture)
		if fixedTicks is None:
			totalTicks = momentum.ticksForVelocity(
				velocityY,
				speedPercent=settings["speed"],
				maxTicks=settings["maxTicks"],
			)
		else:
			totalTicks = float(fixedTicks)
		natural = settings["direction"] == "natural"
		forward = flickUp if natural else not flickUp
		# Wheel up is positive and scrolls backwards, wheel down scrolls forwards.
		sign = -1 if forward else 1
		self._logGesture(gesture, "vertical", velocityY, totalTicks)
		self._resetIndicator(gesture.x, gesture.y)
		self._sessionDiag = None
		self._resetUiaBackend()
		self._prepareFollowScroll(gesture.x, gesture.y)
		self._startGlide(totalTicks, sign, isVertical=True)

	def _scrollHorizontal(self, gesture, toLeft, fixedTicks=None):
		settings = config.conf[ADDON_SECTION]
		directionSign = self._horizontalSign()
		if not directionSign:
			return
		velocityX, _velocityY = _fingerVelocity(gesture)
		if fixedTicks is None:
			totalTicks = momentum.ticksForVelocity(
				velocityX,
				speedPercent=settings["speed"],
				maxTicks=settings["maxTicks"],
			)
		else:
			totalTicks = float(fixedTicks)
		# The content follows the fingers: a flick to the left moves it left,
		# and the horizontal wheel is defined the other way round.
		sign = (1 if toLeft else -1) * directionSign
		self._logGesture(gesture, "horizontal", velocityX, totalTicks)
		self._resetIndicator(gesture.x, gesture.y)
		self._sessionDiag = None
		self._resetUiaBackend()
		self._prepareFollowScroll(gesture.x, gesture.y)
		self._startGlide(totalTicks, sign, isVertical=False)

	def _logGesture(self, gesture, axisName, velocity, totalTicks):
		log.info(
			"NaturalScrolling: %s mode=%s axis=%s v=%.0f px/s ticks=%.2f pointer=(%d,%d)"
			% (
				gesture.identifiers[0],
				getattr(gesture, "mode", "?"),
				axisName,
				abs(velocity),
				totalTicks,
				gesture.x,
				gesture.y,
			),
		)

	def _step(self, generation):
		if generation != self._generation or self._stepIndex >= len(self._steps):
			return
		started = time.perf_counter()
		if self._glideSession is not None:
			self._sessionDiag = self._glideSession.diag
		stepTicks = self._steps[self._stepIndex]
		self._stepIndex += 1
		self._pendingDelta += stepTicks * self._sign * winUser.WHEEL_DELTA
		if self._fullNotches:
			wheelDelta = int(self._pendingDelta / winUser.WHEEL_DELTA) * winUser.WHEEL_DELTA
		else:
			wheelDelta = int(self._pendingDelta)
		self._pendingDelta -= wheelDelta
		if wheelDelta:
			if not self._performScroll(wheelDelta, self._isVertical):
				self._cancelAnimation()
				return
			self._indicatorTick(self._isVertical)
		if self._stepIndex < len(self._steps):
			elapsedMs = (time.perf_counter() - started) * 1000.0
			delayMs = max(0, int(round(momentum.INTERVAL_MS - elapsedMs)))
			core.callLater(delayMs, self._step, generation)
		else:
			self._finishAnimation()

	def _finishAnimation(self):
		session = self._glideSession
		if session is not None:
			self._sessionDiag = session.diag
		if self._pendingDelta:
			self._performScroll(int(self._pendingDelta), self._isVertical)
		self._steps = []
		self._pendingDelta = 0.0
		self._restorePointer()
		self._logSessionDiag("glide-finished", session)
		self._scheduleFinalIndicator(self._isVertical)

	@script(
		# Translators: Description of the two finger flick up gesture.
		description=_("Scrolls the content under the fingers forward, with momentum"),
		category=SCRCAT_TOUCH,
		gestures=(
			"ts(text):2finger_flickUp",
			"ts(object):2finger_flickUp",
			"ts(browse):2finger_flickUp",
		),
	)
	def script_scrollWithFlickUp(self, gesture):
		self._scroll(gesture, flickUp=True)

	@script(
		# Translators: Description of the two finger flick down gesture.
		description=_("Scrolls the content under the fingers backward, with momentum"),
		category=SCRCAT_TOUCH,
		gestures=(
			"ts(text):2finger_flickDown",
			"ts(object):2finger_flickDown",
			"ts(browse):2finger_flickDown",
		),
	)
	def script_scrollWithFlickDown(self, gesture):
		self._scroll(gesture, flickUp=False)

	@script(
		# Translators: Description of the sequential two finger gesture ending in a downward flick.
		description=_("Scrolls the content under the fingers backward after a quick two finger flick sequence"),
		category=SCRCAT_TOUCH,
		gestures=_SEQUENTIAL_END_DOWN,
	)
	def script_scrollWithSequentialDown(self, gesture):
		self._scroll(gesture, flickUp=False, fixedTicks=_SEQUENTIAL_TICKS)

	@script(
		# Translators: Description of the sequential two finger gesture ending in an upward flick.
		description=_("Scrolls the content under the fingers forward after a quick two finger flick sequence"),
		category=SCRCAT_TOUCH,
		gestures=_SEQUENTIAL_END_UP,
	)
	def script_scrollWithSequentialUp(self, gesture):
		self._scroll(gesture, flickUp=True, fixedTicks=_SEQUENTIAL_TICKS)

	@script(
		# Translators: Description of the two finger flick to the left.
		description=_("Scrolls the content under the fingers to the left, with momentum"),
		category=SCRCAT_TOUCH,
		gestures=(
			"ts(text):2finger_flickLeft",
			"ts(object):2finger_flickLeft",
			"ts(browse):2finger_flickLeft",
		),
	)
	def script_scrollWithFlickLeft(self, gesture):
		self._scrollHorizontal(gesture, toLeft=True)

	@script(
		# Translators: Description of the two finger flick to the right.
		description=_("Scrolls the content under the fingers to the right, with momentum"),
		category=SCRCAT_TOUCH,
		gestures=(
			"ts(text):2finger_flickRight",
			"ts(object):2finger_flickRight",
			"ts(browse):2finger_flickRight",
		),
	)
	def script_scrollWithFlickRight(self, gesture):
		self._scrollHorizontal(gesture, toLeft=False)

	@script(
		# Translators: Description of the sequential two finger gesture ending in a flick to the left.
		description=_(
			"Scrolls the content under the fingers to the left after a quick two finger flick sequence",
		),
		category=SCRCAT_TOUCH,
		gestures=_SEQUENTIAL_END_LEFT,
	)
	def script_scrollWithSequentialLeft(self, gesture):
		self._scrollHorizontal(gesture, toLeft=True, fixedTicks=_SEQUENTIAL_TICKS)

	@script(
		# Translators: Description of the sequential two finger gesture ending in a flick to the right.
		description=_(
			"Scrolls the content under the fingers to the right after a quick two finger flick sequence",
		),
		category=SCRCAT_TOUCH,
		gestures=_SEQUENTIAL_END_RIGHT,
	)
	def script_scrollWithSequentialRight(self, gesture):
		self._scrollHorizontal(gesture, toLeft=False, fixedTicks=_SEQUENTIAL_TICKS)

	def _clickAt(self, x, y, secondary=False):
		try:
			winUser.setCursorPos(int(x), int(y))
			if secondary:
				mouseHandler.doSecondaryClick()
			else:
				mouseHandler.doPrimaryClick()
			return True
		except Exception:
			log.exception("NaturalScrolling: could not click at the touch position")
			return False

	@script(
		# Translators: Description of the double tap activation with click fallback.
		description=_(
			"Activates the object under the fingers, or clicks it when it has no accessibility action",
		),
		category=SCRCAT_TOUCH,
		gesture="ts:double_tap",
	)
	def script_activateWithFallback(self, gesture):
		pos = api.getReviewPosition()
		if objectBelowLockScreenAndWindowsIsLocked(pos.obj):
			return
		try:
			pos.activate()
			if isinstance(gesture, touchHandler.TouchInputGesture):
				touchHandler.handler.notifyInteraction(pos.NVDAObjectAtStart)
			ui.message(_("Activate"))
			return
		except NotImplementedError:
			pass
		obj = api.getNavigatorObject()
		while obj and not objectBelowLockScreenAndWindowsIsLocked(obj):
			try:
				actionName = obj.getActionName()
			except Exception:
				actionName = _("Activate")
			try:
				obj.doAction()
				if isinstance(gesture, touchHandler.TouchInputGesture):
					touchHandler.handler.notifyInteraction(obj)
				ui.message(actionName)
				return
			except NotImplementedError:
				pass
			obj = obj.parent
		if isinstance(gesture, touchHandler.TouchInputGesture):
			if self._clickAt(gesture.x, gesture.y):
				ui.message(_("Click"))
				return
		ui.message(_("No action"))

	@script(
		# Translators: Description of the double tap and hold gesture.
		description=_("Opens the context menu at the touched position"),
		category=SCRCAT_TOUCH,
		gesture="ts:double_tapAndHold",
	)
	def script_rightClickAtTouch(self, gesture):
		if objectBelowLockScreenAndWindowsIsLocked(api.getNavigatorObject()):
			return
		self._clickAt(gesture.x, gesture.y, secondary=True)
