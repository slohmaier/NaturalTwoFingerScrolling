# AGENTS.md - Natural 2-finger scrolling

NVDA add-on that adds momentum scrolling for two-finger flicks on touch
screens. Repository is local for now; publishing to GitHub is planned.

## Build and test

```
scons            # package .nvda-addon
scons install    # build and install into %APPDATA%\nvda\addons
scons pot        # regenerate translation template
scons updatePo   # merge template into all .po files
python -m pytest tests -q
```

`xgettext.exe` and `msgfmt.exe` are committed in the repository root because
they are not on PATH on the development machine. The SCons interpreter needs
Python's `markdown` module for the readme HTML.

## Layout

- `addon/globalPlugins/naturalTwoFingerScrolling/__init__.py` - plugin,
  gesture scripts, settings panel and animation loop.
- `addon/globalPlugins/naturalTwoFingerScrolling/touchhook.py` - wraps the
  touch tracker for live following on both axes, with a per-session axis lock,
  and swallows NVDA's two-finger movement gestures.
- `addon/globalPlugins/naturalTwoFingerScrolling/momentum.py` - pure math,
  no NVDA imports, covered by tests.
- `addon/globalPlugins/naturalTwoFingerScrolling/indicator.py` - scroll
  position tone frequency mapping (same formula as NVDA's progress bar beep),
  pure, no NVDA imports, covered by tests. Sound is played with `tones.beep`.
- `taps.py` - pure two-finger tap, plural tap and tap-and-hold detector.
- `pinch.py` - pure pinch distance, midpoint and lock threshold math.
- Touch ownership: `touchhook.py` swallows all two-finger gestures from NVDA
  and runs the add-on's own two-finger processor; taps and tap-and-hold are
  re-emitted synthetically via `TouchInputGesture`, flicks emit a synthetic
  NVDA flick gesture first and then start the momentum glide, holds are
  swallowed, pinch is injected as native Windows touch through `touchinject.py`
  (coalesced to about 80 Hz). Fallback flick script bindings are removed while
  the touch hook works. No startup warning or binding conflict check.
- `addon/locale/<lang>/LC_MESSAGES/nvda.po` - translations, tracked in git.
  Crowdin sync runs weekly via `.github/workflows/crowdinL10n.yml` and needs
  the `CROWDIN_TOKEN` repository secret.
- `buildVars.py` - add-on metadata and the list of source files.
- Generated and git-ignored: `.mo`, `.html`, generated `.ini`, `.nvda-addon`.

## Documentation location

The canonical NVDA touch documentation - NVDA configuration, Windows settings,
gestures, cheat sheets and the deployable `.nvdaprofile` - lives outside this
repository:

`C:\Users\stefa\ownCloud\Personal\AppData\NVDATouch`

When the add-on changes anything the touch setup depends on (gestures,
swallowed gestures, pointer behaviour, calibration), update that folder first,
then the pointers in `~/admin/AGENTS.md` and here. The folder is synced through
ownCloud and is used to roll the setup out to other touch devices via
`NVDAProfileManagerCLI.exe`.

## Conventions

- Tabs for indentation, maximum line length 110 (see `flake8.ini`).
- All user-facing strings in `_()` with a `Translators:` comment above.
- Base language English; German is maintained as the author's language.
- Do not rename or move the config section `naturalTwoFingerScrolling`, it
  holds user settings.
- Gestures are bound per touch mode (`ts(text)`, `ts(object)`, `ts(browse)`),
  never with the generic `ts:` identifier, so that touch modes of other
  add-ons keep working.

## Release policy

- GitHub releases (tag, notes and attached `.nvda-addon`) may be created as
  requested.
- Never submit the add-on to the NVDA Add-on Store and never update the store
  listing: submission and store updates are done personally by the maintainer
  only. Do not open PRs, tickets or send mails for the store either.

## Known constraints

- NVDA resolves the mode specific gesture identifier before the generic one,
  and global plugins before `globalCommands`, so these bindings win over the
  built-in review mode gestures.
- The wheel event targets the window under the mouse pointer, which is why the
  pointer is moved to the touch point.
- UIA scroll backend: `_prepareScrollBackend` walks the NVDA object chain at
  the touch point for a ScrollPattern. If the point is blank and that chain has
  no scroll pattern, `_scrollContainerCache`/`_findScrollContainerInTree` find
  the smallest scrollable element containing the point in the foreground
  window's UIA tree and cache it per window. It computes percent per wheel notch
  from view size and element extent, and scrolls with `SetScrollPercent` during
  follow and glide. Wheel events are the fallback when no ScrollPattern is
  available. `_uiaScrollBy` runs only on the main thread; follow deltas are
  queued from the touch thread. The pointer is moved or nudged only on the wheel
  fallback path.
- Some applications (verified with OpenCode Desktop) ignore wheel events at the
  touch point until a pointer move happens while no touch is active. This only
  affects the wheel fallback: after the fingers lift and the synthetic flick is
  emitted, `_nudgePointer` moves the pointer one pixel and back (30 ms apart,
  then 20 ms settle) before the glide starts, unless pointer behaviour is `off`
  or the UIA backend is active.
- Partial wheel deltas are honoured by Chromium and most Win32 apps; the
  "full notches" option covers applications that are not.
- The horizontal axis uses `MOUSEEVENTF_HWHEEL`. Browsers (Brave, Chromium,
  Firefox) honour it; the File Explorer file list and several text editors
  ignore it. Verified on the Yoga: Explorer does not scroll sideways, and that
  is accepted - no Shift+wheel or UIA fallback.
- The axis is locked per gesture after `momentum.AXIS_LOCK_THRESHOLD_PX`, so
  diagonal flicks scroll one axis only. With `horizontal` off, the horizontal
  flicks are no longer swallowed, so NVDA keeps its own actions for them.
