# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: live touch tracking.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Live follow layer for two-finger scrolling, pinch zoom and taps.

This module wraps two NVDA methods:

- ``touchTracker.TrackerManager.update`` to observe the raw finger positions
  while the fingers are on the screen, so the content can follow them, pinches
  can zoom, and two-finger taps can be detected.
- ``inputCore.InputManager.executeGesture`` to swallow NVDA's own two-finger
  gestures that the add-on handles itself: flicks and holds, pinch while pinch
  zoom is on, and taps and tap-and-hold which are re-emitted synthetically.

Both scroll axes are followed. The dominant axis is locked once the fingers
have moved far enough, so a slightly diagonal flick does not scroll two ways at
once. A pinch is locked before the axis when the finger distance changes first.
"""

import threading
import time

import core
import inputCore
import mouseHandler
import touchHandler
import touchTracker
import winUser
from logHandler import log

from . import momentum
from . import pinch
from . import taps

_MOVEMENT_ACTIONS = frozenset(
	{
		touchTracker.TouchAction.FLICK_UP,
		touchTracker.TouchAction.FLICK_DOWN,
		touchTracker.TouchAction.FLICK_LEFT,
		touchTracker.TouchAction.FLICK_RIGHT,
		touchTracker.TouchAction.HOLD,
		touchTracker.TouchAction.HOVER,
		touchTracker.TouchAction.HOVER_DOWN,
		touchTracker.TouchAction.HOVER_UP,
		touchTracker.TouchAction.FLICK_RIGHT_THEN_LEFT,
		touchTracker.TouchAction.FLICK_LEFT_THEN_RIGHT,
		touchTracker.TouchAction.FLICK_UP_THEN_DOWN,
		touchTracker.TouchAction.FLICK_DOWN_THEN_UP,
		touchTracker.TouchAction.FLICK_RIGHT_THEN_UP,
		touchTracker.TouchAction.FLICK_RIGHT_THEN_DOWN,
		touchTracker.TouchAction.FLICK_LEFT_THEN_UP,
		touchTracker.TouchAction.FLICK_LEFT_THEN_DOWN,
		touchTracker.TouchAction.FLICK_UP_THEN_RIGHT,
		touchTracker.TouchAction.FLICK_UP_THEN_LEFT,
		touchTracker.TouchAction.FLICK_DOWN_THEN_RIGHT,
		touchTracker.TouchAction.FLICK_DOWN_THEN_LEFT,
	},
)

#: Movement actions whose outcome is horizontal. They stay with NVDA while
#: horizontal scrolling is switched off.
_HORIZONTAL_ACTIONS = frozenset(
	{
		touchTracker.TouchAction.FLICK_LEFT,
		touchTracker.TouchAction.FLICK_RIGHT,
		touchTracker.TouchAction.FLICK_RIGHT_THEN_LEFT,
		touchTracker.TouchAction.FLICK_LEFT_THEN_RIGHT,
		touchTracker.TouchAction.FLICK_UP_THEN_RIGHT,
		touchTracker.TouchAction.FLICK_UP_THEN_LEFT,
		touchTracker.TouchAction.FLICK_DOWN_THEN_RIGHT,
		touchTracker.TouchAction.FLICK_DOWN_THEN_LEFT,
	},
)

#: Movement actions whose outcome is vertical.
_VERTICAL_ACTIONS = _MOVEMENT_ACTIONS - _HORIZONTAL_ACTIONS

_PINCH_ACTIONS = frozenset(
	action
	for action in (
		getattr(touchTracker.TouchAction, "PINCH_IN", None),
		getattr(touchTracker.TouchAction, "PINCH_OUT", None),
	)
	if action is not None
)

#: Minimum time between two wheel events while following, in seconds.
_MIN_SEND_INTERVAL = 0.008

#: Minimum time between two zoom wheel events during a pinch, in seconds.
_MIN_ZOOM_SEND_INTERVAL = 0.03


class TouchHook:
	"""Wraps NVDA's touch layer for scrolling, pinch zoom and synthetic taps."""

	def __init__(
		self,
		isEnabled,
		getPixelsPerTick,
		getHorizontalSign,
		isPinchZoomEnabled,
		isZoomFullNotchesEnabled,
		onDown,
		onStart,
		onLift,
		onScroll,
		onPinchStart,
		onZoom,
		onPinchEnd,
		onTaps,
	):
		self._isEnabled = isEnabled
		self._getPixelsPerTick = getPixelsPerTick
		self._getHorizontalSign = getHorizontalSign
		self._isPinchZoomEnabledCallback = isPinchZoomEnabled
		self._isZoomFullNotchesEnabledCallback = isZoomFullNotchesEnabled
		self._onDown = onDown
		self._onStart = onStart
		self._onLift = onLift
		self._onScroll = onScroll
		self._onPinchStart = onPinchStart
		self._onZoom = onZoom
		self._onPinchEnd = onPinchEnd
		self._onTaps = onTaps
		self._originalUpdate = None
		self._originalExecuteGesture = None
		self._installed = False
		self._session = None
		self._endedAt = 0.0
		self._taps = taps.TapDetector()
		self._tapLock = threading.Lock()
		self._tapTimerToken = 0

	def _isHorizontalEnabled(self):
		try:
			return self._getHorizontalSign() != 0
		except Exception:
			log.debugWarning("NaturalScrolling: could not read the horizontal setting", exc_info=True)
			return False

	def _horizontalSign(self):
		try:
			return -1 if self._getHorizontalSign() < 0 else 1
		except Exception:
			return 1

	def _isPinchZoomEnabled(self):
		try:
			return bool(self._isPinchZoomEnabledCallback())
		except Exception:
			log.debugWarning("NaturalScrolling: could not read the pinch setting", exc_info=True)
			return False

	def _isZoomFullNotchesEnabled(self):
		try:
			return bool(self._isZoomFullNotchesEnabledCallback())
		except Exception:
			log.debugWarning("NaturalScrolling: could not read the zoom notch setting", exc_info=True)
			return False

	def install(self):
		if self._installed:
			return True
		try:
			self._originalUpdate = touchTracker.TrackerManager.update
			self._originalExecuteGesture = inputCore.InputManager.executeGesture
			hook = self
			originalUpdate = self._originalUpdate
			originalExecuteGesture = self._originalExecuteGesture

			def update(manager, ID, x, y, complete=False):
				# The completed tracker is removed by the original, so snapshot it first.
				completedTracker = manager.singleTouchTrackersByID.get(ID) if complete else None
				result = originalUpdate(manager, ID, x, y, complete)
				try:
					hook._onUpdate(manager, ID, x, y, complete, completedTracker)
				except Exception:
					log.exception("NaturalScrolling: error while following touch")
				return result

			def executeGesture(manager, gesture):
				try:
					if hook._shouldSwallow(gesture):
						return None
				except Exception:
					log.exception("NaturalScrolling: error while filtering a gesture")
				return originalExecuteGesture(manager, gesture)

			touchTracker.TrackerManager.update = update
			inputCore.InputManager.executeGesture = executeGesture
			self._installed = True
			log.info("NaturalScrolling: live touch tracking installed")
			return True
		except Exception:
			log.exception("NaturalScrolling: could not install live touch tracking")
			self._restore()
			return False

	def terminate(self):
		self._restore()

	def _restore(self):
		if self._originalUpdate is not None:
			touchTracker.TrackerManager.update = self._originalUpdate
			self._originalUpdate = None
		if self._originalExecuteGesture is not None:
			inputCore.InputManager.executeGesture = self._originalExecuteGesture
			self._originalExecuteGesture = None
		self._installed = False
		with self._tapLock:
			self._tapTimerToken += 1
			self._taps.reset()

	def sendGesture(self, gesture):
		"""Execute a synthetic gesture through NVDA's original gesture handler."""
		if self._originalExecuteGesture is None:
			return
		try:
			self._originalExecuteGesture(inputCore.manager, gesture)
		except inputCore.NoInputGestureAction:
			pass
		except Exception:
			log.exception("NaturalScrolling: could not execute synthetic gesture")

	def _shouldSwallow(self, gesture):
		if not self._installed or not self._isEnabled():
			return False
		if not isinstance(gesture, touchHandler.TouchInputGesture):
			return False
		tracker = gesture.tracker
		action = tracker.action
		if tracker.numFingers == 2:
			if action in (touchTracker.TouchAction.TAP, touchTracker.TouchAction.TAP_AND_HOLD):
				return True
			if action in _PINCH_ACTIONS:
				return self._isPinchZoomEnabled()
		if tracker.actionCount > 1:
			return False
		actions = _MOVEMENT_ACTIONS if self._isHorizontalEnabled() else _VERTICAL_ACTIONS
		if tracker.numFingers != 2:
			# Swallow leftover one-finger flicks right after a two-finger
			# session, so a remaining finger cannot navigate or cancel the glide.
			if (
				tracker.numFingers == 1
				and action in actions
				and time.time() - self._endedAt < 0.4
			):
				return True
			return False
		return action in actions

	def _scheduleTapTimerLocked(self, now):
		deadline = self._taps.nextDeadline()
		self._tapTimerToken += 1
		token = self._tapTimerToken
		if deadline is None:
			return
		delayMs = max(0, int((deadline - now) * 1000.0) + 1)
		core.callLater(delayMs, self._onTapTimer, token)

	def _onTapTimer(self, token):
		if not self._installed:
			return
		events = []
		now = time.time()
		with self._tapLock:
			if token != self._tapTimerToken:
				return
			events = self._taps.tick(now)
			self._scheduleTapTimerLocked(now)
		if events:
			core.callLater(0, self._dispatchTapEvents, events)

	def _dispatchTapEvents(self, events):
		if self._onTaps is not None:
			try:
				self._onTaps(events)
			except Exception:
				log.exception("NaturalScrolling: tap callback failed")

	def _onUpdate(self, manager, ID, x, y, complete, completedTracker):
		now = time.time()
		if not self._isEnabled():
			if self._session is not None:
				self._endSession()
			with self._tapLock:
				self._tapTimerToken += 1
				self._taps.reset()
			return
		events = []
		with self._tapLock:
			if complete:
				events.extend(self._taps.up(ID, x, y, now))
			else:
				events.extend(self._taps.down(ID, x, y, now))
			self._scheduleTapTimerLocked(now)
			consumed = self._taps.contactConsumed
		if events:
			core.callLater(0, self._dispatchTapEvents, events)
		if complete and completedTracker is not None and self._session is not None:
			try:
				velocityX, velocityY = completedTracker.getVelocity()
				self._session["liftVelocitiesX"].append(velocityX)
				self._session["liftVelocitiesY"].append(velocityY)
			except Exception:
				log.debugWarning("NaturalScrolling: could not read lift velocity", exc_info=True)
		activeTrackers = list(manager.singleTouchTrackersByID.values())
		if not activeTrackers:
			if self._session is not None:
				self._endSession()
			return
		if len(activeTrackers) != 2:
			if self._session is not None:
				self._session["lastX"] = None
				self._session["lastY"] = None
			return
		averageX = (activeTrackers[0].x + activeTrackers[1].x) / 2.0
		averageY = (activeTrackers[0].y + activeTrackers[1].y) / 2.0
		if self._session is None:
			self._session = {
				"mode": None,
				"axis": None,
				"originX": averageX,
				"originY": averageY,
				"lastX": averageX,
				"lastY": averageY,
				"pendingX": 0.0,
				"pendingY": 0.0,
				"lastSend": 0.0,
				"pixelsPerTick": max(1.0, float(self._getPixelsPerTick())),
				"liftVelocitiesX": [],
				"liftVelocitiesY": [],
				"startDistance": pinch.distance(
					activeTrackers[0].x,
					activeTrackers[0].y,
					activeTrackers[1].x,
					activeTrackers[1].y,
				),
				"pinchStartDistance": 0.0,
				"pinchAccumulator": None,
				"pinchPointerX": None,
				"pinchPointerY": None,
				"lastZoomSend": 0.0,
			}
			if self._onDown is not None:
				try:
					self._onDown(averageX, averageY)
				except Exception:
					log.exception("NaturalScrolling: down callback failed")
			return
		session = self._session
		if consumed:
			session["mode"] = "taphold"
			return
		mode = session["mode"]
		if mode == "taphold":
			return
		if mode is None:
			dx = averageX - session["originX"]
			dy = averageY - session["originY"]
			currentDistance = pinch.distance(
				activeTrackers[0].x,
				activeTrackers[0].y,
				activeTrackers[1].x,
				activeTrackers[1].y,
			)
			distanceChange = abs(currentDistance - session["startDistance"])
			if (
				self._isPinchZoomEnabled()
				and pinch.isPinchLock(session["startDistance"], currentDistance)
				and distanceChange >= max(abs(dx), abs(dy))
			):
				session["mode"] = "pinch"
				session["pinchStartDistance"] = session["startDistance"]
				session["pinchAccumulator"] = pinch.PinchAccumulator(session["startDistance"])
				midX, midY = pinch.midpoint(
					activeTrackers[0].x,
					activeTrackers[0].y,
					activeTrackers[1].x,
					activeTrackers[1].y,
				)
				session["pinchPointerX"] = midX
				session["pinchPointerY"] = midY
				if self._onPinchStart is not None:
					try:
						self._onPinchStart(midX, midY)
					except Exception:
						log.exception("NaturalScrolling: pinch start callback failed")
				return
			axis = momentum.lockAxis(dx, dy)
			if axis is None:
				return
			session["mode"] = "scroll"
			session["axis"] = axis
			session["lastX"] = averageX
			session["lastY"] = averageY
			self._notifyStart(session["originX"], session["originY"])
			return
		if mode == "pinch":
			currentDistance = pinch.distance(
				activeTrackers[0].x,
				activeTrackers[0].y,
				activeTrackers[1].x,
				activeTrackers[1].y,
			)
			accumulator = session["pinchAccumulator"]
			accumulator.accumulate(currentDistance)
			if now - session["lastZoomSend"] >= _MIN_ZOOM_SEND_INTERVAL:
				wheelDelta = accumulator.take(
					fullNotches=self._isZoomFullNotchesEnabled(),
				)
				if wheelDelta:
					session["lastZoomSend"] = now
					midX, midY = pinch.midpoint(
						activeTrackers[0].x,
						activeTrackers[0].y,
						activeTrackers[1].x,
						activeTrackers[1].y,
					)
					lastX = session["pinchPointerX"]
					lastY = session["pinchPointerY"]
					movePointer = (
						lastX is None
						or lastY is None
						or pinch.distance(lastX, lastY, midX, midY) >= 8.0
					)
					if movePointer:
						session["pinchPointerX"] = midX
						session["pinchPointerY"] = midY
					if self._onZoom is not None:
						try:
							self._onZoom(wheelDelta, midX, midY, movePointer)
						except Exception:
							log.exception("NaturalScrolling: zoom callback failed")
			return
		axis = session["axis"]
		if axis == momentum.AXIS_X and not self._isHorizontalEnabled():
			session["lastX"] = averageX
			return
		if session["lastX"] is None:
			session["lastX"] = averageX
			session["lastY"] = averageY
			return
		isVertical = axis == momentum.AXIS_Y
		if isVertical:
			delta = averageY - session["lastY"]
			session["lastY"] = averageY
		else:
			delta = averageX - session["lastX"]
			session["lastX"] = averageX
		if not delta:
			return
		units = momentum.unitsForMovement(
			delta,
			session["pixelsPerTick"],
			isVertical=isVertical,
		)
		if not isVertical:
			units *= self._horizontalSign()
		if isVertical:
			session["pendingY"] += units
			pending = session["pendingY"]
		else:
			session["pendingX"] += units
			pending = session["pendingX"]
		wheelDelta = int(pending)
		if not wheelDelta:
			return
		if now - session["lastSend"] < _MIN_SEND_INTERVAL:
			return
		session["lastSend"] = now
		if isVertical:
			session["pendingY"] -= wheelDelta
		else:
			session["pendingX"] -= wheelDelta
		self._sendWheel(wheelDelta, isVertical)

	def _notifyStart(self, x, y):
		if self._onStart is None:
			return
		try:
			self._onStart(x, y)
		except Exception:
			log.exception("NaturalScrolling: start callback failed")

	def _sendWheel(self, wheelDelta, isVertical):
		try:
			mouseHandler.scrollMouseWheel(wheelDelta, isVertical=isVertical)
		except Exception:
			log.exception("NaturalScrolling: could not send a wheel event")
			return
		if self._onScroll is not None:
			try:
				self._onScroll(isVertical)
			except Exception:
				log.exception("NaturalScrolling: scroll callback failed")

	def _endSession(self):
		session, self._session = self._session, None
		self._endedAt = time.time()
		if session is None:
			return
		mode = session["mode"]
		if mode == "pinch":
			if self._onPinchEnd is not None:
				try:
					self._onPinchEnd()
				except Exception:
					log.exception("NaturalScrolling: pinch end callback failed")
			return
		if mode == "taphold":
			return
		axis = session["axis"]
		liftX = max(session["liftVelocitiesX"], key=abs) if session["liftVelocitiesX"] else 0.0
		liftY = max(session["liftVelocitiesY"], key=abs) if session["liftVelocitiesY"] else 0.0
		if axis is None:
			if mode is None:
				axis = momentum.AXIS_X if abs(liftX) > abs(liftY) else momentum.AXIS_Y
			else:
				return
		isVertical = axis == momentum.AXIS_Y
		pending = session["pendingY"] if isVertical else session["pendingX"]
		if pending:
			self._sendWheel(int(pending), isVertical)
		velocity = liftY if isVertical else liftX
		if not isVertical and not self._isHorizontalEnabled():
			velocity = 0.0
		try:
			self._onLift(axis, velocity)
		except Exception:
			log.exception("NaturalScrolling: lift callback failed")
