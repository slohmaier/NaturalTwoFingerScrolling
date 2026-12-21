# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: momentum scrolling for touch screens in NVDA.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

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
from . import indicator
from . import momentum
from . import touchhook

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
	"zoomFullNotches": "boolean(default=True)",
	# Retained for profiles created by 0.4.0; no longer used.
	"shownFirstRunNotice": "boolean(default=False)",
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


def _scrollPercentFromElement(element, isVertical):
	"""Return the scroll position of a UIA element in percent, or None."""
	try:
		from comInterfaces import UIAutomationClient as UIA
	except ImportError:
		try:
			from comtypes.gen import UIAutomationClient as UIA
		except ImportError:
			return None
	try:
		pattern = element.GetCurrentPattern(UIA.UIA_ScrollPatternId)
	except Exception:
		return None
	if not pattern:
		return None
	try:
		scrollPattern = pattern.QueryInterface(UIA.IUIAutomationScrollPattern)
		scrollable = (
			scrollPattern.CurrentVerticallyScrollable
			if isVertical
			else scrollPattern.CurrentHorizontallyScrollable
		)
		if not scrollable:
			return None
		percent = (
			scrollPattern.CurrentVerticalScrollPercent
			if isVertical
			else scrollPattern.CurrentHorizontalScrollPercent
		)
	except Exception:
		return None
	if percent is None or percent < 0 or percent > 100:
		return None
	return float(percent)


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

		# Translators: Check box to zoom with a two-finger pinch.
		self.pinchZoomCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Zoom with a two-finger pinch"),
			),
		)
		self.pinchZoomCheckBox.SetValue(settings["pinchZoom"])

		# Translators: Check box to send zoom in full wheel notches instead of fractional deltas.
		self.zoomFullNotchesCheckBox = helper.addItem(
			wx.CheckBox(
				self,
				label=_("Zoom in full wheel notches (recommended; turn off only for apps that support partial zoom)"),
			),
		)
		self.zoomFullNotchesCheckBox.SetValue(settings["zoomFullNotches"])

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
		settings["pinchZoom"] = self.pinchZoomCheckBox.GetValue()
		settings["zoomFullNotches"] = self.zoomFullNotchesCheckBox.GetValue()


def _openInputGestures(payload=None):
	try:
		wx.CallAfter(gui.mainFrame.onInputGesturesCommand, None)
	except Exception:
		log.exception("NaturalScrolling: could not open Input Gestures")


class WarningDialog(gui.message.MessageDialog):
	"""Non-modal NVDA warning dialog with general text, conflict table and buttons."""

	_CONTENT_WIDTH = 460

	def __init__(self, parent, text, conflicts):
		self._messageText = text
		self._conflicts = list(conflicts or [])
		self._conflictList = None
		openButton = gui.message.Button(
			id=gui.message.ReturnCode.CUSTOM_1,
			# Translators: Button label to open NVDA's Input Gestures settings dialog.
			label=_("&Open Input Gestures"),
			callback=_openInputGestures,
			closesDialog=True,
		)
		super().__init__(
			parent,
			text,
			title=_("Natural 2-finger scrolling"),
			buttons=(openButton, gui.message.DefaultButton.CLOSE),
		)
		self.setFallbackAction(gui.message.ReturnCode.CLOSE)
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)

	def _createMessageControl(self):
		control = wx.TextCtrl(
			self,
			value="",
			style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_NO_VSCROLL | wx.BORDER_NONE,
		)
		control.SetBackgroundColour(self.GetBackgroundColour())
		control.SetForegroundColour(self.GetForegroundColour())
		control.SetMinSize(wx.Size(self._CONTENT_WIDTH, 150))
		control.Bind(wx.EVT_SET_FOCUS, self._onMessageFocus)
		return control

	def _addContents(self, contentsSizer):
		if not self._conflicts:
			return
		# Translators: Label for the table of swallowed touch gestures that are also bound in NVDA.
		self._conflictList = contentsSizer.addLabeledControl(
			_("Touch gestures taken over by the add-on that are also bound in NVDA:"),
			wx.ListCtrl,
			style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_HRULES | wx.LC_VRULES,
		)
		self._conflictList.InsertColumn(0, _("Touch gesture"))
		self._conflictList.InsertColumn(1, _("Bound NVDA command"))
		for gesture, command in self._conflicts:
			index = self._conflictList.InsertItem(self._conflictList.GetItemCount(), gesture)
			self._conflictList.SetItem(index, 1, command)
		self._conflictList.SetColumnWidth(0, 190)
		self._conflictList.SetColumnWidth(1, 300)
		self._conflictList.SetMinSize(wx.Size(510, 200))

	def _wrapMessageControl(self):
		pass

	def _wrappedLineCount(self, text, width):
		control = self._messageControl
		dc = wx.ClientDC(control)
		dc.SetFont(control.GetFont())
		count = 0
		for paragraph in str(text).splitlines() or [""]:
			if not paragraph:
				count += 1
				continue
			line = ""
			for word in paragraph.split(" "):
				trial = word if not line else line + " " + word
				if dc.GetTextExtent(trial)[0] <= width:
					line = trial
				else:
					if line:
						count += 1
					line = word
			count += 1
		return count, dc.GetCharHeight()

	def setMessage(self, message):
		self._messageControl.SetValue(message)
		lines, lineHeight = self._wrappedLineCount(message, self._CONTENT_WIDTH - 8)
		height = max(120, lines * lineHeight + 16)
		self._messageControl.SetMinSize(wx.Size(self._CONTENT_WIDTH, height))
		self._isLayoutFullyRealized = False
		return self

	def _onCharHook(self, event):
		if event.GetKeyCode() == wx.WXK_TAB and self._messageControl.HasFocus():
			target = self._conflictList
			if target is None:
				target = self.FindWindow(gui.message.ReturnCode.CUSTOM_1)
			if target is not None:
				target.SetFocus()
			return
		event.Skip()

	def _onMessageFocus(self, event):
		event.Skip()
		core.callLater(150, self._announceText)

	def _announceText(self):
		# NVDA reads only the current line of a multiline edit control on focus,
		# so speak the full message after the focus event has been handled.
		try:
			if self._messageControl.HasFocus():
				ui.message(self._messageText)
		except Exception:
			pass

	def _onShowEvent(self, event):
		super()._onShowEvent(event)
		self._messageControl.SetFocus()
		self._messageControl.SetInsertionPoint(0)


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
		self._indicatorLastPlayed = 0.0
		self._indicatorLastPercent = None
		self._indicatorToken = 0
		self._ctrlPressed = False
		self._hook = touchhook.TouchHook(
			isEnabled=lambda: config.conf[ADDON_SECTION]["follow"],
			getPixelsPerTick=lambda: config.conf[ADDON_SECTION]["followPixelsPerTick"],
			getHorizontalSign=self._horizontalSign,
			isPinchZoomEnabled=lambda: config.conf[ADDON_SECTION]["pinchZoom"],
			isZoomFullNotchesEnabled=lambda: config.conf[ADDON_SECTION]["zoomFullNotches"],
			onDown=self._onTouchDown,
			onStart=self._onTouchStart,
			onLift=self._onTouchLift,
			onScroll=self._onFollowScroll,
			onPinchStart=self._onPinchStart,
			onZoom=self._onPinchZoom,
			onPinchEnd=self._onPinchEnd,
			onTaps=self._onTaps,
		)
		self._hook.install()
		security.post_sessionLockStateChanged.register(self._onSessionLockStateChanged)
		inputCore.decide_executeGesture.register(self._onGesture)
		NVDASettingsDialog.categoryClasses.append(NaturalScrollingPanel)
		core.callLater(1000, self._checkSwallowedBindings)

	def terminate(self):
		self._releaseCtrl()
		security.post_sessionLockStateChanged.unregister(self._onSessionLockStateChanged)
		if self._hook is not None:
			self._hook.terminate()
			self._hook = None
		inputCore.decide_executeGesture.unregister(self._onGesture)
		self._cancelAnimation()
		try:
			NVDASettingsDialog.categoryClasses.remove(NaturalScrollingPanel)
		except ValueError:
			pass
		super().terminate()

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
		# Called on the main thread shortly after startup.
		if self._hook is None:
			return
		try:
			conflicts = self._findSwallowedBindings()
			if not conflicts:
				return
			# Translators: General warning shown on startup when swallowed touch gestures are bound in NVDA.
			text = _(
				"Natural 2-finger scrolling takes over some touch gestures while content follows "
				"the fingers. The gestures listed below are also bound to NVDA commands, so those "
				"commands will not run from touch while the add-on handles the gesture. Change or "
				"remove these bindings in Input Gestures, or turn off the corresponding option in "
				"the add-on settings.",
			)
			rows = [
				(self._gestureDescription(identifier), ", ".join(commands))
				for identifier, commands in conflicts
			]
			log.info(
				"NaturalScrolling: swallowed gestures bound: %s"
				% ", ".join(identifier for identifier, _commands in conflicts),
			)
			parent = gui.mainFrame if gui.mainFrame else None
			dialog = WarningDialog(parent, text, rows)
			dialog.Show()
		except Exception:
			log.debugWarning("NaturalScrolling: could not check gesture bindings", exc_info=True)

	def _onSessionLockStateChanged(self, isNowLocked):
		"""Release touch while the session is locked and restore it afterwards.

		Windows needs the touch to show the sign-in screen and the PIN pad, so
		NVDA gives it up for the locked period. No speech is available on the
		lock screen in this configuration, by design.
		"""
		try:
			self._releaseCtrl()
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

	def _onFollowScroll(self, isVertical):
		# Called from the touch thread after a wheel event while following.
		if not config.conf[ADDON_SECTION]["scrollIndicator"]:
			return
		core.callLater(0, self._indicatorTick, isVertical)

	def _scrollPercentAt(self, isVertical):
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

	def _movePointer(self, x, y):
		settings = config.conf[ADDON_SECTION]
		if settings["pointer"] == "off":
			return
		try:
			oldPosition = winUser.getCursorPos()
			winUser.setCursorPos(x, y)
		except Exception:
			log.debugWarning("Could not move the mouse pointer", exc_info=True)
			return
		if settings["pointer"] == "restore" and self._restorePosition is None:
			self._restorePosition = oldPosition

	def _onTouchDown(self, x, y):
		# Called from the touch thread when two fingers touch the screen.
		self._releaseCtrl()
		self._cancelAnimation()
		self._scrollPoint = None
		self._indicatorLastPlayed = 0.0
		self._indicatorLastPercent = None
		self._indicatorToken += 1

	def _onTouchStart(self, x, y):
		# Called from the touch thread when the gesture locks to scroll or pinch.
		self._cancelAnimation()
		self._resetIndicator(x, y)
		self._movePointer(int(x), int(y))
		log.info(
			"NaturalScrolling: follow start pointer=(%d,%d) px/tick=%d"
			% (x, y, config.conf[ADDON_SECTION]["followPixelsPerTick"]),
		)

	def _pressCtrl(self):
		if self._ctrlPressed:
			return
		try:
			winUser.keybd_event(0x11, 0, 0, 0)
			self._ctrlPressed = True
		except Exception:
			log.exception("NaturalScrolling: could not press Ctrl for pinch zoom")

	def _releaseCtrl(self):
		if not self._ctrlPressed:
			return
		self._ctrlPressed = False
		try:
			winUser.keybd_event(0x11, 0, 2, 0)
		except Exception:
			log.exception("NaturalScrolling: could not release Ctrl after pinch zoom")

	def _onPinchStart(self, x, y):
		self._cancelAnimation()
		self._scrollPoint = None
		self._movePointer(int(x), int(y))
		self._pressCtrl()
		log.info("NaturalScrolling: pinch start midpoint=(%d,%d)" % (x, y))

	def _onPinchEnd(self):
		self._releaseCtrl()
		self._restorePointer()

	def _onPinchZoom(self, wheelDelta, x, y, movePointer):
		try:
			if movePointer:
				self._movePointer(int(x), int(y))
			if wheelDelta:
				mouseHandler.scrollMouseWheel(int(wheelDelta), isVertical=True)
		except Exception:
			log.exception("NaturalScrolling: could not send pinch zoom")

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
				log.debug(
					"NaturalScrolling: synthetic %s count=%d at (%d,%d) mode=%s"
					% (kind, count, x, y, mode),
				)
			except Exception:
				log.exception("NaturalScrolling: could not emit synthetic touch gesture")

	def _onTouchLift(self, axis, velocity):
		# Called from the touch thread when the two fingers leave the screen.
		core.callLater(0, self._startGlideFromLift, axis, velocity)

	def _startGlideFromLift(self, axis, velocity):
		isVertical = axis != momentum.AXIS_X
		if not isVertical and not self._horizontalSign():
			self._scheduleFinalIndicator(isVertical)
			return
		# A tap or a very slow release should not produce momentum.
		if abs(velocity) < 80:
			log.debug("NaturalScrolling: lift too slow for a glide (%.0f px/s)" % abs(velocity))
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
		self._startGlide(totalTicks, sign, isVertical)

	def _startGlide(self, totalTicks, sign, isVertical=True):
		self._cancelAnimation()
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
		self._movePointer(gesture.x, gesture.y)
		self._logGesture(gesture, "vertical", velocityY, totalTicks)
		self._resetIndicator(gesture.x, gesture.y)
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
		self._movePointer(gesture.x, gesture.y)
		self._logGesture(gesture, "horizontal", velocityX, totalTicks)
		self._resetIndicator(gesture.x, gesture.y)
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
		stepTicks = self._steps[self._stepIndex]
		self._stepIndex += 1
		self._pendingDelta += stepTicks * self._sign * winUser.WHEEL_DELTA
		if self._fullNotches:
			wheelDelta = int(self._pendingDelta / winUser.WHEEL_DELTA) * winUser.WHEEL_DELTA
		else:
			wheelDelta = int(self._pendingDelta)
		self._pendingDelta -= wheelDelta
		if wheelDelta:
			try:
				mouseHandler.scrollMouseWheel(wheelDelta, isVertical=self._isVertical)
			except Exception:
				log.exception("Could not send a wheel event")
				self._cancelAnimation()
				return
			self._indicatorTick(self._isVertical)
		if self._stepIndex < len(self._steps):
			core.callLater(momentum.INTERVAL_MS, self._step, generation)
		else:
			self._finishAnimation()

	def _finishAnimation(self):
		if self._pendingDelta:
			try:
				mouseHandler.scrollMouseWheel(int(self._pendingDelta), isVertical=self._isVertical)
			except Exception:
				log.exception("Could not send the last wheel event")
		self._steps = []
		self._pendingDelta = 0.0
		self._restorePointer()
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
