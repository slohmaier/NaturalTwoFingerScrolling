# Natural 2-finger scrolling

An NVDA add-on that gives touch screens momentum scrolling with two fingers,
similar to a phone or tablet.

The add-on follows your two fingers while they move: the content under the
fingers scrolls with them, vertically and sideways. When the fingers leave the
screen, the measured speed continues as a short gliding tail.

To do this it wraps NVDA's raw touch tracker and takes over two-finger
movement gestures. NVDA's own actions for those gestures (review mode cycling,
two-finger document navigation) do not run while the add-on is active. Taps
stay with NVDA: two-finger tap still stops speech, two-finger double tap still
opens the NVDA menu, one-finger exploration is untouched.

The axis of a gesture is locked once the fingers have moved far enough, so a
slightly diagonal flick does not scroll two ways at once.

If the wrapping is unavailable, for example after a future NVDA change, the
add-on falls back to scrolling after the finished flick.

## Download

The latest packaged add-on is attached to the releases:

https://github.com/slohmaier/NaturalTwoFingerScrolling/releases

## Usage

Flick up, down, left or right with two fingers over the content you want to
scroll. The faster the flick, the further it goes. The content under your
fingers scrolls, not necessarily the window with the focus.

By default a flick up scrolls forward, like Android and iOS, and the content
moves with your fingers on both axes.

Sideways scrolling uses the horizontal mouse wheel. Browsers such as Brave,
Chromium and Firefox honour it; File Explorer's file list and several text
editors ignore it, so there sideways scrolling does nothing. If sideways
scrolling runs the wrong way on your device, turn on "Reverse the sideways
scrolling direction".

## Settings

The add-on adds a category "Natural 2-finger scrolling" to NVDA's settings:

- Scroll direction: natural (flick up scrolls forward) or traditional.
- Scroll speed in percent: scales the gliding tail for a given lift speed.
- Pointer behaviour: keep the pointer at the touch point, restore it after
  the glide, or leave the pointer alone.
- Send only full wheel notches: for applications that ignore partial wheel
  deltas.
- Content follows the two fingers while they move, and the sensitivity in
  pixels per wheel tick for that follow phase.
- Also scroll sideways with two fingers: turns the horizontal axis on or off.
- Reverse the sideways scrolling direction: for devices or applications where
  sideways scrolling runs the wrong way.

## Interaction with NVDA

The add-on binds the two-finger flick up, down, left and right gestures in the
text, object and browse touch modes, plus the sequential two-finger gestures
that NVDA forms when two quick flicks follow each other. For those sequences
the direction of the second flick wins, so a quick up-then-down scrolls
backward instead of being swallowed. NVDA's own bindings for the plain flicks,
which cycle the review modes, are therefore not executed while the add-on is
active. The review mode commands remain available and can be bound to other
gestures, for example three-finger flicks, in NVDA's Input Gestures dialog.

Two-finger flicks left and right used to run NVDA's word navigation in text
mode; while sideways scrolling is enabled they scroll horizontally instead.
Switch "Also scroll sideways with two fingers" off to get the old behaviour
back. Two-finger tap (stop speech) and two-finger double tap (NVDA menu) are
not affected, and custom touch modes added by other add-ons are not captured.

## Building

Requirements:

- SCons
- Python's `markdown` module in the interpreter that runs SCons
- gettext tools (`xgettext`, `msgfmt`); `msgfmt.exe` and `xgettext.exe` are
  bundled in the repository root for Windows

Commands:

```
scons            # build the .nvda-addon package
scons install    # build and install into the current user's NVDA
scons pot        # regenerate the translation template
scons updatePo   # merge the template into all .po files
python -m pytest tests -q
```

## Translations

All user-facing strings are wrapped in `_()` and marked with a
`Translators:` comment. The base language is English. Translation files live
in `addon/locale/<language>/LC_MESSAGES/nvda.po`; the `.mo` files and the
translated `manifest.ini` are generated during the build and are not tracked
in git.

Translations are managed through the NVDA community Crowdin project. The
`Crowdin l10n` workflow (`.github/workflows/crowdinL10n.yml`) runs weekly,
uploads the gettext template, exports translations that reach the minimum
translation percentage and commits the updated locale and documentation files.
It requires the `CROWDIN_TOKEN` repository secret.

## License

GNU General Public License version 2 or later, see `COPYING.txt`.
