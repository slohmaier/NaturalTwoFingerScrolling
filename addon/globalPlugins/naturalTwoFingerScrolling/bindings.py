# -*- coding: UTF-8 -*-
# Startup conflict check for swallowed touch gestures in the Natural 2-finger
# scrolling add-on. This module must stay free of NVDA imports so it can be
# tested standalone.

_VERTICAL_ACTIONS = (
	"flickup",
	"flickdown",
	"hold",
	"hover",
	"hoverdown",
	"hoverup",
	"flickupthendown",
	"flickdownthenup",
	"flickrightthendown",
	"flickleftthendown",
	"flickrightthenup",
	"flickleftthenup",
)

_HORIZONTAL_ACTIONS = (
	"flickleft",
	"flickright",
	"flickrightthenleft",
	"flickleftthenright",
	"flickupthenright",
	"flickupthenleft",
	"flickdownthenright",
	"flickdownthenleft",
)

_PINCH_ACTIONS = ("pinchin", "pinchout")


def swallowedGestureNames(follow=True, horizontal=True, pinchZoom=True):
	"""Return the two-finger gesture names swallowed by the add-on."""
	if not follow:
		return frozenset()
	actions = list(_VERTICAL_ACTIONS)
	if horizontal:
		actions.extend(_HORIZONTAL_ACTIONS)
	if pinchZoom:
		actions.extend(_PINCH_ACTIONS)
	return frozenset("2finger_%s" % action for action in actions)


def isSwallowedIdentifier(identifier, names):
	"""Return whether an NVDA gesture identifier matches a swallowed gesture."""
	if not identifier:
		return False
	lower = str(identifier).lower()
	prefix, sep, body = lower.partition(":")
	if not sep or not prefix.startswith("ts"):
		return False
	actionPart = body.rsplit("+", 1)[-1]
	return actionPart in names


def findConflicts(bindings, names):
	"""Group bound gestures that match swallowed names.

	:param bindings: Iterable of ``(identifier, commandLabel)`` pairs.
	:param names: Swallowed gesture names from :func:`swallowedGestureNames`.
	:return: List of ``(identifier, [commandLabel, ...])`` sorted by identifier.
	"""
	conflicts = {}
	for identifier, command in bindings:
		if not isSwallowedIdentifier(identifier, names):
			continue
		entries = conflicts.setdefault(identifier, [])
		if command not in entries:
			entries.append(command)
	return sorted(conflicts.items(), key=lambda item: item[0].lower())
