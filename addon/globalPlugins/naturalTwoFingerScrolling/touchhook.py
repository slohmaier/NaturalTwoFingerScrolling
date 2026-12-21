# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: live touch tracking.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Live follow layer for two-finger scrolling.

This module wraps two NVDA methods:

- ``touchTracker.TrackerManager.update`` to observe the raw finger positions
  while the fingers are on the screen, so the content can follow them.
- ``inputCore.InputManager.executeGesture`` to swallow NVDA's own two-finger
  movement gestures, so review mode cycling and document navigation do not
  run while our scrolling owns those fingers.

Both axes are followed. The dominant axis is locked once the fingers have
moved far enough, so a slightly diagonal flick does not scroll two ways at
once.

Taps and plurals (two-finger tap, two-finger double tap) are not swallowed.
"""

import time

import core
import inputCore
import mouseHandler
import touchHandler
import touchTracker
import winUser
from logHandler import log

from . import momentum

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

#: Minimum time between two wheel events while following, in seconds.
_MIN_SEND_INTERVAL = 0.008


class TouchHook:
	"""Wraps NVDA's touch layer to provide live two-finger scrolling."""

	def __init__(self, isEnabled, getPixelsPerTick, getHorizontalSign, onStart, onLift, onScroll=None):
		self._isEnabled = isEnabled
		self._getPixelsPerTick = getPixelsPerTick
		self._getHorizontalSign = getHorizontalSign
		self._onStart = onStart
		self._onLift = onLift
		self._onScroll = onScroll
		self._originalUpdate = None
		self._originalExecuteGesture = None
		self._installed = False
		self._session = None
		self._endedAt = 0.0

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
					hook._onUpdate(manager, complete, completedTracker)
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

	def _shouldSwallow(self, gesture):
		if not self._installed or not self._isEnabled():
			return False
		if not isinstance(gesture, touchHandler.TouchInputGesture):
			return False
		tracker = gesture.tracker
		if tracker.actionCount > 1:
			return False
		actions = _MOVEMENT_ACTIONS if self._isHorizontalEnabled() else _VERTICAL_ACTIONS
		if tracker.numFingers != 2:
			# Swallow leftover one-finger flicks right after a two-finger
			# session, so a remaining finger cannot navigate or cancel the glide.
			if (
				tracker.numFingers == 1
				and tracker.action in actions
				and time.time() - self._endedAt < 0.4
			):
				return True
			return False
		return tracker.action in actions

	def _onUpdate(self, manager, complete, completedTracker):
		if not self._isEnabled():
			if self._session is not None:
				self._endSession()
			return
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
				# One finger is still down or a third one joined; pause following
				# until there are exactly two again.
				self._session["lastX"] = None
				self._session["lastY"] = None
			return
		averageX = sum(tracker.x for tracker in activeTrackers) / 2.0
		averageY = sum(tracker.y for tracker in activeTrackers) / 2.0
		if self._session is None:
			self._session = {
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
			}
			try:
				self._onStart(averageX, averageY)
			except Exception:
				log.exception("NaturalScrolling: start callback failed")
			return
		axis = self._session["axis"]
		if axis is None:
			axis = momentum.lockAxis(
				averageX - self._session["originX"],
				averageY - self._session["originY"],
			)
			if axis is None:
				return
			self._session["axis"] = axis
			self._session["lastX"] = averageX
			self._session["lastY"] = averageY
			return
		if axis == momentum.AXIS_X and not self._isHorizontalEnabled():
			self._session["lastX"] = averageX
			return
		if self._session["lastX"] is None:
			self._session["lastX"] = averageX
			self._session["lastY"] = averageY
			return
		isVertical = axis == momentum.AXIS_Y
		if isVertical:
			delta = averageY - self._session["lastY"]
			self._session["lastY"] = averageY
		else:
			delta = averageX - self._session["lastX"]
			self._session["lastX"] = averageX
		if not delta:
			return
		units = momentum.unitsForMovement(
			delta,
			self._session["pixelsPerTick"],
			isVertical=isVertical,
		)
		if not isVertical:
			units *= self._horizontalSign()
		if isVertical:
			self._session["pendingY"] += units
			pending = self._session["pendingY"]
		else:
			self._session["pendingX"] += units
			pending = self._session["pendingX"]
		wheelDelta = int(pending)
		if not wheelDelta:
			return
		now = time.time()
		if now - self._session["lastSend"] < _MIN_SEND_INTERVAL:
			return
		self._session["lastSend"] = now
		if isVertical:
			self._session["pendingY"] -= wheelDelta
		else:
			self._session["pendingX"] -= wheelDelta
		self._sendWheel(wheelDelta, isVertical)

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
		axis = session["axis"]
		liftX = max(session["liftVelocitiesX"], key=abs) if session["liftVelocitiesX"] else 0.0
		liftY = max(session["liftVelocitiesY"], key=abs) if session["liftVelocitiesY"] else 0.0
		if axis is None:
			# Too short to lock while following; the lift direction decides.
			axis = momentum.AXIS_X if abs(liftX) > abs(liftY) else momentum.AXIS_Y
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
