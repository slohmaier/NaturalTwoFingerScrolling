# Natural 2-finger scrolling

An NVDA add-on that gives touch screens natural, phone-like two-finger
gestures: momentum scrolling, a scroll position tone, pinch to zoom, and
custom two-finger gesture processing.

## Features

- Two-finger scrolling with live following and a gliding momentum tail, on the
  vertical axis and sideways.
- Smart scroll backend: scrolls the control under the fingers directly through
  its UI Automation ScrollPattern when available, so content follows the
  fingers live even in applications that delay or suppress wheel events during
  touch (for example OpenCode Desktop and Chromium-based windows). Falls back
  to synthetic mouse wheel events elsewhere.
- Scroll position tone: during scrolling and at the end, a short beep whose
  pitch follows the scroll position, using NVDA's progress-bar beep.
- Pinch to zoom: two fingers apart or together zoom in and out with native
  application zoom through Windows touch injection.
- Custom two-finger touch processor: while content-follow is active, all
  two-finger gestures are swallowed instead of being processed by NVDA. The
  add-on detects taps, double/triple/quadruple taps and tap-and-hold itself and
  emits the touch gestures synthetically to NVDA, so Input Gestures bindings
  for them keep working. Flick gestures are emitted synthetically to NVDA first
  and then scroll with momentum; holds and pinches complete the handling.
- Settings for direction, speed, pointer behaviour, sensitivity, sideways
  scrolling, scroll tone and pinch zoom.
- English and German interface.

One-finger exploration, three- and four-finger gestures and edge gestures stay
with NVDA. If the NVDA touch wrapping is unavailable, for example after a
future NVDA change, the add-on falls back to scrolling after finished flicks.

The axis of a gesture is locked once the fingers have moved far enough, so a
slightly diagonal flick does not scroll two ways at once.

## Download

The latest packaged add-on is attached to the releases:

https://github.com/slohmaier/NaturalTwoFingerScrolling/releases

## Usage

Flick up, down, left or right with two fingers over the content you want to
scroll. The faster the flick, the further it goes. The content under your
fingers scrolls, not necessarily the window with the focus.

By default a flick up scrolls forward, like Android and iOS, and the content
moves with your fingers on both axes.

When the content under the fingers exposes a UI Automation ScrollPattern (for
example Chromium-based windows and OpenCode Desktop), the add-on prefers
scrolling it directly through UI Automation at the touch point. This keeps the
content following the fingers live, avoids applications that delay or ignore
wheel events during touch, and leaves the pointer where it is. If no
ScrollPattern is found, the add-on falls back to synthetic mouse wheel events;
for applications such as OpenCode Desktop that only accept them after a
pointer move while no touch is active, it then briefly nudges the pointer one
pixel to the side and back before the momentum glide (unless pointer behaviour
is set to "Do not move the pointer").

Sideways scrolling uses the horizontal UI Automation scroll pattern when
available and otherwise the horizontal mouse wheel. On the wheel fallback,
browsers such as Brave, Chromium and Firefox honour it; File Explorer's file
list and several text editors ignore it, so there sideways scrolling does
nothing. If sideways scrolling runs the wrong way on your device, turn on
"Reverse the sideways scrolling direction".

Pinch two fingers together or apart to zoom in or out. The two finger
contacts are injected as native Windows touch under your fingers, so
applications handle the pinch with their own native zoom. Applications that do
not handle native touch pinch do nothing. Pinch zoom requires the
content-follows option to be on.

## Settings

The add-on adds a category "Natural 2-finger scrolling" to NVDA's settings:

- Scroll direction: natural (flick up scrolls forward) or traditional.
- Scroll speed in percent: scales the gliding tail for a given lift speed.
- Pointer behaviour: keep the pointer at the touch point, restore it after
  the glide, or leave the pointer alone. This applies to the wheel fallback
  path; the UI Automation path leaves the pointer untouched.
- Send only full wheel notches: for applications that ignore partial wheel
  deltas.
- Content follows the two fingers while they move, and the sensitivity in
  pixels per wheel tick for that follow phase.
- Also scroll sideways with two fingers: turns the horizontal axis on or off.
- Reverse the sideways scrolling direction: for devices or applications where
  sideways scrolling runs the wrong way.
- Play a scroll position tone while scrolling: on by default. It uses the same
  beep as NVDA's progress bar and the same pitch mapping, `beep minimum
  frequency * 2 ** (percent / 25)`: with the default minimum of 110 Hz that is
  110 Hz at the top, 440 Hz in the centre and 1760 Hz at the bottom. A tone
  plays during scrolling, at most every 250 ms, and a final tone sounds when
  scrolling stops. Applications that do not expose their scroll position
  through UI Automation stay silent.
- Zoom with a two-finger pinch: on by default. Uses native Windows touch
  injection, so applications receive a real two-finger pinch at the finger
  positions and zoom with their own native handling. If touch injection is
  unavailable, pinch zoom does nothing.

## Interaction with NVDA

The add-on wraps NVDA's raw touch tracker and filters NVDA's touch gestures.
While content-follow is active, every two-finger gesture is swallowed by the
add-on's filter and processed by the add-on's own two-finger processor instead
of NVDA's gesture handlers. Two-finger taps, double/triple/quadruple taps and
tap-and-hold are recognized by the add-on and emitted again as synthetic NVDA
touch gestures (`ts:2finger_tap`, `2finger_double_tap`, `2finger_tapandhold`
and their plural forms), so two-finger tap still stops speech, two-finger
double tap still opens the NVDA menu, and custom Input Gestures bindings for
these gestures keep working.

Two-finger flicks are first emitted again as synthetic NVDA touch gestures
(`ts:2finger_flickUp/Down/Left/Right` and mode variants), so commands bound to
them in Input Gestures, including NVDA's default review-mode and
word-navigation bindings or other add-ons, run before the momentum scrolling
starts. Holds are used by the add-on for scrolling and are not emitted. Pinch
in and out is used for pinch zoom while that option is on. With "Also scroll
sideways with two fingers" off, horizontal two-finger flicks are not swallowed
and stay with NVDA. The review mode commands remain available and can be bound
to other gestures, for example three-finger flicks, in NVDA's Input Gestures
dialog.

If the wrapping is unavailable, for example after a future NVDA change, the
add-on falls back to its script bindings on the two-finger flicks in text,
object and browse touch modes, plus the sequential two-finger flick gestures.
Those fallback bindings are removed while the touch hook works, so synthetic
flicks resolve to NVDA and user bindings instead of the add-on itself.
One-finger exploration and three- or four-finger gestures are never swallowed.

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
