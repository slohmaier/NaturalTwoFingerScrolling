# -*- coding: UTF-8 -*-
# Natural 2-finger scrolling: follow delta coalescing.
# Copyright (C) 2026 Stefan Lohmaier
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Per-gesture accumulator for follow scroll deltas.

The touch thread adds wheel deltas here. Only the first delta of a batch asks
the caller to schedule a main-thread drain, so a slow UIA call cannot build an
unbounded queue of callbacks; all deltas arriving before the next drain are
coalesced into one net amount per axis.
"""

import threading


class FollowSession:
	"""Hold follow deltas and scheduling state for one touch gesture."""

	def __init__(self, diag=None, x=0, y=0):
		self.diag = diag
		self.x = int(x)
		self.y = int(y)
		self._lock = threading.Lock()
		self._pending = {}
		self._scheduled = False
		self.received = 0
		self.coalesced = 0
		self.drains = 0

	def add(self, wheelDelta, isVertical):
		"""Add a delta from the touch thread.

		Returns True when the caller must schedule the drain callback.
		"""
		with self._lock:
			self.received += 1
			self._pending[isVertical] = self._pending.get(isVertical, 0.0) + float(wheelDelta)
			if self._scheduled:
				self.coalesced += 1
				return False
			self._scheduled = True
			return True

	def take(self):
		"""Return and clear the pending deltas as (amount, isVertical) pairs."""
		with self._lock:
			pending = self._pending
			self._pending = {}
			items = [(value, isVertical) for isVertical, value in pending.items() if value]
			if items:
				self.drains += 1
			return items

	def shouldReschedule(self):
		"""Keep the scheduled state while more deltas arrived; otherwise clear it."""
		with self._lock:
			if self._pending:
				return True
			self._scheduled = False
			return False

	def stats(self):
		"""Return received, coalesced and drained counts for diagnostics."""
		with self._lock:
			return self.received, self.coalesced, self.drains
