# -*- coding: UTF-8 -*-

# Build customizations
# Change this file instead of sconstruct or manifest files, whenever possible.


# Since some strings in `addon_info` are translatable,
# we need to include them in the .po files.
# Gettext recognizes only strings given as parameters to the `_` function.
# To avoid initializing translations in this module we simply roll our own "fake" `_` function
# which returns whatever is given to it as an argument.
def _(arg):
	return arg


# Add-on information variables
addon_info = {
	# add-on Name/identifier, internal for NVDA
	"addon_name": "naturalTwoFingerScrolling",
	# Add-on summary, usually the user visible name of the addon.
	# Translators: Summary for this add-on
	# to be shown on installation and add-on information found in Add-ons Manager.
	"addon_summary": _("Natural 2-finger scrolling"),
	# Add-on description
	# Translators: Long description to be shown for this add-on on add-on information from add-ons manager
	"addon_description": _(
		"""Momentum scrolling with two fingers on a touch screen.
Flick up, down, left or right with two fingers to scroll the content under your fingers.
The scroll speed follows the flick speed and the content keeps gliding briefly
after your fingers leave the screen, similar to a phone or tablet.
Uses the control's UI Automation scroll pattern when available and falls back
to mouse wheel events; also supports sideways scrolling, pinch to zoom and
two-finger taps."""
	),
	# Add-on changelog
	# Translators: Changelog shown for this add-on in the add-on store.
	"addon_changelog": _("""0.5.0: Pinch to zoom with native Windows touch injection, synthetic two-finger tap, double/triple/quadruple tap and tap-and-hold gestures, and a UI Automation scroll backend for live following and momentum in applications that delay or suppress wheel events during touch, with mouse wheel fallback. Includes horizontal UIA scrolling and leaves the pointer untouched on the UIA path.
0.4.0: Scroll position tone while scrolling, with the same beep and pitch mapping as NVDA's progress bar, on by default in the add-on settings. One-time notice dialog on first load about the taken-over two-finger gestures.
0.3.0: Sideways scrolling with two fingers, axis lock per gesture, and new settings for the horizontal axis.
0.2.7: Touch is released on the lock screen so Windows handles the swipe and PIN pad; no Narrator handover.
0.2.1: Double tap activation with click fallback and double tap and hold for the context menu.
0.2.0: First release with live two-finger following and momentum glide."""),
	# version
	"addon_version": "0.5.0",
	# Author(s)
	"addon_author": "Stefan Lohmaier <stefan@slohmaier.de>",
	# URL for the add-on documentation support
	"addon_url": "https://github.com/slohmaier/NaturalTwoFingerScrolling",
	# Documentation file name
	"addon_docFileName": "readme.html",
	# Minimum NVDA version supported (e.g. "2018.3.0", minor version is optional)
	"addon_minimumNVDAVersion": "2026.3.0",
	# Last NVDA version supported/tested (e.g. "2018.4.0", ideally more recent than minimum version)
	"addon_lastTestedNVDAVersion": "2026.3.3",
	# Add-on update channel (default is None, denoting stable releases,
	# and for development releases, use "dev".)
	# Do not change unless you know what you are doing!
	"addon_updateChannel": None,
}

# Define the python files that are the sources of your add-on.
pythonSources = ["addon/globalPlugins/naturalTwoFingerScrolling/*.py"]

# Files that contain strings for translation. Usually your python sources
i18nSources = pythonSources + ["buildVars.py"]

# Files that will be ignored when building the nvda-addon file
# Paths are relative to the addon directory, not to the root directory of your addon sources.
excludedFiles = ["globalPlugins/naturalTwoFingerScrolling/__pycache__"]

# Base language for the NVDA add-on
# If your add-on is written in a language other than english, modify this variable.
# For example, set baseLanguage to "es" if your add-on is primarily written in spanish.
baseLanguage = "en"

# Markdown extensions for add-on documentation
# Most add-ons do not require additional Markdown extensions.
markdownExtensions = []







