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
from . import touchinject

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

#: Minimum time between two injected touch frames during a pinch, in seconds.
_MIN_INJECT_INTERVAL = 0.012


class TouchHook:
	"""Wraps NVDA's touch layer for scrolling, pinch zoom and synthetic taps."""

	def __init__(
		self,
		isEnabled,
		getPixelsPerTick,
		getHorizontalSign,
		isPinchZoomEnabled,
		onDown,
		onStart,
		onLift,
		onScrollDelta,
		onTaps,
		onMove=None,
	):
		self._isEnabled = isEnabled
		self._getPixelsPerTick = getPixelsPerTick
		self._getHorizontalSign = getHorizontalSign
		self._isPinchZoomEnabledCallback = isPinchZoomEnabled
		self._onDown = onDown
		self._onStart = onStart
		self._onLift = onLift
		self._onScrollDelta = onScrollDelta
		self._onTaps = onTaps
		self._onMove = onMove
		self._originalUpdate = None
		self._originalExecuteGesture = None
		self._installed = False
		self._session = None
		self._endedAt = 0.0
		self._taps = taps.TapDetector()
		self._tapLock = threading.Lock()
		self._tapTimerToken = 0
		self._injector = touchinject.TouchInjector()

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

	def _finishNativePinch(self, session):
		if not session.get("pinchNative"):
			return
		session["pinchNative"] = False
		latest = session.get("pinchLatestPoints") or []
		last = session.get("pinchLastPoints") or []
		if latest and latest != last:
			try:
				self._injector.move(latest)
			except Exception:
				log.debugWarning("NaturalScrolling: could not send final native pinch frame", exc_info=True)
		try:
			self._injector.up()
		except Exception:
			log.debugWarning("NaturalScrolling: could not finish native pinch", exc_info=True)
		startDistance = session.get("pinchStartDistanceActual", 0.0)
		endDistance = session.get("pinchLatestDistance", startDistance)
		direction = "out" if endDistance >= startDistance else "in"
		log.info(
			"NaturalScrolling: gesture pinch direction=%s distance=%.0f->%.0f "
			"updates=%d skipped=%d duration=%.0fms retries=%d"
			% (
				direction,
				startDistance,
				endDistance,
				session.get("pinchUpdates", 0),
				session.get("pinchSkipped", 0),
				(time.time() - session.get("pinchStartedAt", time.time())) * 1000.0,
				self._injector.retries,
			),
		)

	def cancelInjection(self):
		session = self._session
		if session is not None and session.get("pinchNative"):
			self._finishNativePinch(session)
			session["mode"] = "pinchDone"
			return
		try:
			self._injector.cancel()
		except Exception:
			log.debugWarning("NaturalScrolling: could not cancel native pinch", exc_info=True)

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
		self.cancelInjection()
		self._restore()

	def _restore(self):
		if self._session is not None and self._session.get("pinchNative"):
			self._finishNativePinch(self._session)
			self._session["mode"] = "pinchDone"
		try:
			self._injector.cancel()
		except Exception:
			log.debugWarning("NaturalScrolling: could not cancel native pinch", exc_info=True)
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
				if self._session.get("pinchNative"):
					self._finishNativePinch(self._session)
					self._session["mode"] = "pinchDone"
				self._session["lastX"] = None
				self._session["lastY"] = None
			return
		averageX = (activeTrackers[0].x + activeTrackers[1].x) / 2.0
		averageY = (activeTrackers[0].y + activeTrackers[1].y) / 2.0
		if self._session is None:
			self._session = {
				"mode": None,
				"axis": None,
				"downTime": now,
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
				"pinchNative": False,
				"pinchLastPoints": [],
				"pinchLatestPoints": [],
				"pinchLastInjectTime": 0.0,
				"pinchStartDistanceActual": 0.0,
				"pinchLatestDistance": 0.0,
				"pinchUpdates": 0,
				"pinchSkipped": 0,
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
		if mode in ("taphold", "pinchDone"):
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
				points = [
					(activeTrackers[0].x, activeTrackers[0].y),
					(activeTrackers[1].x, activeTrackers[1].y),
				]
				startDistance = pinch.distance(
					points[0][0],
					points[0][1],
					points[1][0],
					points[1][1],
				)
				if not self._injector.down(points):
					log.info(
						"NaturalScrolling: pinch injection failed (error=%s)"
						% self._injector.lastError,
					)
					session["mode"] = "pinchDone"
					return
				session["pinchNative"] = True
				session["pinchLastPoints"] = points
				session["pinchLatestPoints"] = points
				session["pinchLastInjectTime"] = now
				session["pinchStartDistanceActual"] = startDistance
				session["pinchLatestDistance"] = startDistance
				session["pinchStartedAt"] = now
				session["pinchUpdates"] = 0
				session["pinchSkipped"] = 0
				log.info(
					"NaturalScrolling: native pinch start points=(%d,%d)(%d,%d) distance=%.0f"
					% (points[0][0], points[0][1], points[1][0], points[1][1], startDistance),
				)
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
			points = [
				(activeTrackers[0].x, activeTrackers[0].y),
				(activeTrackers[1].x, activeTrackers[1].y),
			]
			session["pinchLatestPoints"] = points
			currentDistance = pinch.distance(
				activeTrackers[0].x,
				activeTrackers[0].y,
				activeTrackers[1].x,
				activeTrackers[1].y,
			)
			session["pinchLatestDistance"] = currentDistance
			if now - session["pinchLastInjectTime"] < _MIN_INJECT_INTERVAL:
				session["pinchSkipped"] = session.get("pinchSkipped", 0) + 1
				return
			session["pinchLastInjectTime"] = now
			if self._injector.move(points):
				session["pinchLastPoints"] = points
				session["pinchUpdates"] = session.get("pinchUpdates", 0) + 1
				return
			log.info(
				"NaturalScrolling: native pinch update failed (error=%s)"
				% self._injector.lastError,
			)
			self._finishNativePinch(session)
			session["mode"] = "pinchDone"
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
		self._notifyMove(delta, isVertical)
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
		self._emitScroll(wheelDelta, isVertical)

	def _notifyStart(self, x, y):
		if self._onStart is None:
			return
		try:
			self._onStart(x, y)
		except Exception:
			log.exception("NaturalScrolling: start callback failed")

	def _notifyMove(self, delta, isVertical):
		if self._onMove is None:
			return
		try:
			self._onMove(delta, isVertical)
		except Exception:
			log.exception("NaturalScrolling: move callback failed")

	def _emitScroll(self, wheelDelta, isVertical):
		if self._onScrollDelta is not None:
			try:
				self._onScrollDelta(wheelDelta, isVertical)
			except Exception:
				log.exception("NaturalScrolling: scroll callback failed")
			return
		try:
			mouseHandler.scrollMouseWheel(wheelDelta, isVertical=isVertical)
		except Exception:
			log.exception("NaturalScrolling: could not send a wheel event")

	def _endSession(self):
		session, self._session = self._session, None
		self._endedAt = time.time()
		if session is None:
			return
		mode = session["mode"]
		if mode in ("pinchDone", "taphold"):
			return
		if mode == "pinch":
			self._finishNativePinch(session)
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
			self._emitScroll(int(pending), isVertical)
		velocity = liftY if isVertical else liftX
		if not isVertical and not self._isHorizontalEnabled():
			velocity = 0.0
		if mode == "scroll" or abs(velocity) >= 80:
			kind = "flick" if abs(velocity) >= 80 else "drag"
			log.info(
				"NaturalScrolling: gesture %s axis=%s v=%.0f px/s duration=%.0fms"
				% (
					kind,
					"vertical" if isVertical else "horizontal",
					abs(velocity),
					(time.time() - session.get("downTime", self._endedAt)) * 1000.0,
				),
			)
		try:
			self._onLift(axis, velocity)
		except Exception:
			log.exception("NaturalScrolling: lift callback failed")
