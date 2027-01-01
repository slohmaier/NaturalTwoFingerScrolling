# Tasks

## Done

- 2026-12-22: Prepared 0.5.0 release metadata: updated description and 0.5.0
  changelog for pinch/taps, UIA scroll backend, horizontal UIA scrolling and
  pointer behaviour; lastTestedNVDAVersion set to 2026.3.3. 32 tests pass.
  Package `naturalTwoFingerScrolling-0.5.0.nvda-addon`, 85964 bytes, SHA256
  `b80e6d1cf41b1206353f27b607edac505f06ea15b475fa09e564e99b809ec052`.

- 2026-11-22: Repository scaffolded from the LangDetectSpeech template.
- 2026-11-22: Momentum engine with velocity based tick mapping.
- 2026-11-22: Two-finger flick bindings for text, object and browse touch modes.
- 2026-11-22: Pointer movement to the touch point, optional restore.
- 2026-11-22: Settings panel and configuration section.
- 2026-11-22: Unit tests for the momentum math.
- 2026-11-22: English and German translations.
- 2026-11-22: Sequential two-finger flick bindings, direction follows the second flick.
- 2026-11-22: Recalibrated momentum: 200 px/s per tick, 2 to 15 ticks, 250 to 900 ms.
- 2026-11-22: INFO diagnostics line `NaturalScrolling:` for tuning on the device.
- 2026-11-22: 0.2.0: live touch tracking. Wraps `touchTracker.TrackerManager.update`
  to follow the fingers and `inputCore.InputManager.executeGesture` to swallow
  two-finger movement gestures. Taps stay with NVDA. Momentum tail at lift.
- 2026-11-22: First working live scrolling, marked by git tag
  `v0.2.0-first-working` (recorded as "first working natural 3 finger scroll"
  in the user's words; the implementation itself follows two fingers).
- 2026-11-22: Glide after lift fixed: session ends at the last finger, fastest
  lift velocity wins, touch hovers no longer cancel the glide, stray one-finger
  flicks after a session are swallowed, threshold lowered to 80 px/s.
- 2026-11-22: Published to GitHub:
  https://github.com/slohmaier/NaturalTwoFingerScrolling, release v0.2.0 with
  the packaged add-on attached.
- 2026-11-22: Double tap activation with click fallback for objects without an
  accessibility action (for example Windows 11 taskbar icons).
- 2026-11-22: Double tap and hold bound to a context menu at the touch point.
- 2026-11-22: Published release v0.2.1 with the packaged add-on attached.
- 2026-11-24: 0.2.2: releases touch support while the session is locked and
  restores it on unlock, so Windows can handle the lock screen swipe and PIN.
- 2026-11-24: 0.2.7: Narrator handover removed at user request. On lock: touch
  released so Windows handles the swipe and PIN pad; no speech at the PIN
  field by design. Narrator no longer started.
- 2026-12-13: 0.3.0: sideways scrolling. Both axes are followed live, the axis
  is locked per gesture after 12 px, horizontal flicks and the sequences ending
  left/right are bound, horizontal glide reuses the momentum math. New settings
  "horizontal" and "horizontalInvert" (for devices where the direction is
  wrong). With "horizontal" off, left/right flicks are no longer swallowed.
- 2026-12-14: 0.3.0 tested on the ThinkPad L13 Yoga: sideways scrolling works
  in Brave and the direction is right (no `horizontalInvert` needed). The File
  Explorer file list ignores `MOUSEEVENTF_HWHEEL` and does not scroll sideways;
  decision: leave it, no Shift+wheel or UIA fallback.
- 2026-12-14: Published release v0.3.0 with the packaged add-on attached:
  https://github.com/slohmaier/NaturalTwoFingerScrolling/releases/tag/v0.3.0
- 2026-12-15: Added Crowdin l10n integration (workflow, scripts, pyproject.toml,
  `.python-version`) and the `addon_changelog` manifest field, matching
  LangDetectSpeech.
- 2026-12-17: 0.4.0: scroll position tone, on by default. During scrolling and
  at the end a short tone plays (at most every 250 ms) whose pitch follows the
  scroll position, using exactly NVDA's progress bar beep: `tones.beep` with
  length 40 ms and `beepMinHZ * 2 ** (percent / 25)` (110 to 1760 Hz with the
  default minimum). Position is read from the UIA ScrollPattern of the object
  under the touch point. Pure math in `indicator.py` with tests; setting
  `scrollIndicator`.
- 2026-12-21: One-time dialog on first load about the two-finger gestures
  taken over (review modes, word navigation), saved with the config flag
  `shownFirstRunNotice` so it is shown only once per profile.
- 2026-12-21: 0.5.0: live pinch zoom via Ctrl+wheel; synthetic two-finger tap,
  plural tap and tap-and-hold gestures emitted through `TouchInputGesture`;
  startup warning on every start when swallowed gestures are bound (all active
  bindings except own scripts).
- 2026-12-21: Pinch zoom smoothed with fractional wheel deltas (accumulator in
  `pinch.py`), Ctrl held for the whole pinch, pointer moved only on lock and
  larger midpoint changes; setting `zoomFullNotches` as fallback. Warning
  dialog widened, wrapped by real font measurement, formatted as blocks.
- 2026-12-21: Pinch zoom switched to full notches by default (1.08 distance
  ratio per notch, max ~33 notches per second), because Chromium treats each
  partial wheel event as a separate zoom step and was far too sensitive.
- 2026-12-21: Warning dialog redesigned: general warning text, two-column
  table of swallowed bound gestures, Open Input Gestures button (closes dialog
  then opens NVDA Input Gestures), Close button.
- 2026-12-21: Native pinch zoom via Windows touch injection (`touchinject.py`,
  `InjectTouchInput`) as default; Ctrl+wheel remains as fallback/setting.
  Touch injection from NVDA's process is not redirected by
  `RegisterPointerInputTarget` per Microsoft docs.
- 2026-12-21: Simplified pinch zoom to native touch injection only. Removed
  Ctrl+wheel fallback, accumulator, Ctrl key handling and the `nativePinch` and
  `zoomFullNotches` settings; injected frames coalesced to about 80 Hz.
- 2026-12-21: New setting `hideInputGesturesWarning` (default False) to hide
  the startup warning, with a "Don't show this warning again" checkbox in the
  warning dialog that saves immediately.
- 2026-12-21: Removed the Input Gestures warning entirely at user request:
  deleted `bindings.py`, its tests, `WarningDialog`, startup mapping scan and
  the hide checkbox. Obsolete config keys kept in `CONFIG_SPEC` for existing
  profiles. Readme documents the taken-over gestures.
- 2026-12-21: Added one diagnostic INFO line per completed two-finger gesture:
  `NaturalScrolling: gesture <tap|double_tap|...|tapandhold|flick|drag|pinch>`
  with axis, velocity or distance, and duration.
- 2026-12-21: Flicks emit a synthetic NVDA flick gesture first, then start the
  momentum glide. Fallback flick script bindings are removed while the touch
  hook is installed so the synthetic gesture reaches NVDA/user/other add-on
  bindings instead of own scripts.
- 2026-12-21: Published release v0.4.0 with the packaged add-on attached:
  https://github.com/slohmaier/NaturalTwoFingerScrolling/releases/tag/v0.4.0

- 2026-12-22: Fixed momentum scrolling in OpenCode Desktop: that app ignores
  wheel events at the touch point until the pointer moves while no touch is
  active. `_nudgePointer` now moves the pointer one pixel and back (30 ms
  apart, 20 ms settle) after the synthetic flick and before the glide starts,
  unless pointer behaviour is off. Verified with injected two-finger swipes
  while monitoring the timeline scroll position; the glide now moves it.

- 2026-12-22: Added a UIA ScrollPattern scroll backend for live follow and
  momentum when available (OpenCode Desktop, Chromium-based windows). It
  resolves the scroll container under the touch point with UIA
  `ElementFromPoint`/`GetParentElement` plus NVDA object parent fallback,
  converts wheel units to percent via view size and element extent, and uses
  `SetScrollPercent` immediately during the drag and glide. Wheel events remain
  the fallback. Verified with injected touch in OpenCode Desktop: the timeline
  moved smoothly during the drag and glide, no `Role.TEXT` or synthetic-flick
  errors. Pure helpers and tests added (32 tests pass).

- 2026-12-22: Cleaned up the UIA path: the pointer is no longer moved or
  nudged when UIA scrolling is active, so OpenCode Mouse Echo is not
  triggered by starting a scroll. Replaced the unreliable UIA ElementFromPoint
  walk with a cached per-window scroll container found by a UIA tree search
  when the NVDA object chain at the touch point has no ScrollPattern (blank
  gaps between messages). Removed duplicate backend preparation and renamed
  the touchhook scroll callback to `onScrollDelta`/`_emitScroll`. Verified on
  text and blank-margin points: scrolling moved, the pointer stayed at
  500,300, and no errors were logged. 32 tests pass.

- 2026-12-22: Updated README high-level features for the UIA scroll backend,
  horizontal UIA scrolling and pointer behaviour only affecting the wheel
  fallback.

- 2027-01-01: Matched wheel worker speed to finger movement: Chromium scrolls
  100 CSS px per 120-unit notch, so wheel units are now
  `deltaPixels * scrollGain / (100/120)` with `scrollGain` default 1.0
  (1:1 content px per finger px) and the glide uses the same gain. Replaced
  NVDA tracker lift velocity with `momentum.recentVelocity` over the last
  120 ms of midpoint samples (median-filtered, zero when stationary before
  lift) and raised the flick threshold to 120 px/s. 51 tests pass.

- 2026-12-31: Added `wheel.py` worker-thread wheel backend (SendInput small
  wheel steps ~100 Hz with fractional accumulator, pointer moved to touch point
  and restored, momentum glide) and made it the default (`wheelWorker = True`).
  Touchpad backend left behind `touchpadBackend = False` after it injected
  frames without visible scrolling during real touch. 46 tests pass.

- 2026-12-31: Touchpad backend fixes after no-scroll test: moves the pointer to
  the touch point when a touchpad gesture starts and restores it after the
  glide; worker no longer wakes on every follow delta, runs on a strict 100 Hz
  deadline with 10 ms `dwTime` steps; first pending delta applied on contact
  start. 43 tests pass.

- 2026-12-31: Added Windows 11 synthetic precision touchpad backend
  `touchpad.py` (CreateSyntheticPointerDevice2 PT_TOUCHPAD +
  InjectSyntheticPointerInput on a 100 Hz worker thread), wired to a new
  touchhook raw-move callback. Calibrated 375 himetric per wheel notch, follow
  deltas scaled from `followPixelsPerTick`, momentum glide and direction signs.
  Falls back to UIA/wheel on failure; `touchpadBackend` config flag default
  true. Fixed `TapDetector.up` for unknown finger IDs. 43 tests pass.

- 2026-12-31: Smoothed follow and glide scheduling: pending follow drains
  reschedule with `callLater(0)` instead of a fixed 16 ms wait, glide steps
  compute `max(0, INTERVAL_MS - elapsed)` per step, and the scroll tone reads
  the cached UIA axis percent instead of querying
  `CurrentVerticalScrollPercent` on the main thread. 39 tests pass.

- 2026-12-31: Coalesced follow scroll deltas per gesture in `follow.py`:
  touch thread accumulates pending vertical/horizontal wheel deltas under a
  lock; only one main-thread drain is scheduled, with coalesced deltas sent
  once per frame and lift flushing the remainder before glide. Per-gesture
  `FollowSession` and diagnostics dict are captured through follow/lift/glide
  callbacks so delayed callbacks no longer overwrite the next gesture's
  diagnostics. Added `follow=received/coalesced/drains` and
  `uiaMs=avg/max` diagnostics. 39 tests pass.

- 2026-12-31: UIA percent-per-notch now uses the scrollable range (content
  extent minus viewport extent) from `viewSize` and the viewport extent
  instead of total content height, so a 120 px notch moves the same physical
  distance on long and short containers. Raised `MAX_PERCENT_PER_NOTCH` from
  10 to 100 percent for short pages. Added pure `scrollableRange` helper and
  session diagnostics `pixelsY`/`pixelsX` (range, content, px/notch). 35 tests
  pass.

- 2026-12-23: Added per-session INFO diagnostics for scroll backend
  troubleshooting: `NaturalScrolling: session ...` at lift and after the glide,
  with backend, source (object-chain/cache/tree/no-scrollpattern), object at
  point, foreground window and container rect, available axes,
  percent-per-notch, UIA percent start/current/target per axis, ok/clamp/
  boundary counts, UIA calls/failures/no-axis, wheel calls/errors, pointer
  moved and nudge state. UIA `SetScrollPercent` failure now logs at INFO once
  per session. 32 tests pass.

- 2027-01-01: Long gestures no longer count as flicks: added
  `FLICK_MAX_DURATION_S = 0.8` and `momentum.isFlick`; `touchhook._endSession`
  passes lift velocity 0 for gestures over 800 ms, so no synthetic flick or
  momentum starts. 52 tests pass.

- 2027-01-01: Added a "Don't show this warning again" checkbox to the warning
  dialog (saves `hideInputGesturesWarning` immediately) and a matching checkbox
  in the add-on settings panel. 55 tests pass.

- 2027-01-01: Startup warning now uses NVDA's `gui.message.HtmlMessageDialog`
  with a full browseable HTML document (heading, paragraphs, conflict list,
  suggested remapping) and Open Input Gestures/Close buttons, shown
  non-modally. 55 tests pass.

- 2027-01-01: Startup warning is now non-modal (`Show()` instead of
  `ShowModal()`), so NVDVA initializes and speaks while the dialog is open;
  Escape or Close destroys it, Open Input Gestures closes it and opens the
  Input Gestures dialog. 55 tests pass.

- 2027-01-01: Replaced the startup gesture warning message box with an
  accessible wx dialog: focusable read-only multiline text control with the
  full warning, conflict list and suggested remapping, plus tab-focusable
  Open Input Gestures and Close buttons, initial focus on text, Escape closes.
  OpenCode native touch injection did not scroll the app, so OpenCode routes
  to the legacy UIA backend again and `touchScrollBackend` defaults to false;
  wheel worker remains for Brave and other apps. 55 tests pass.

- 2027-01-01: Added native touch-drag scroll backend for OpenCode Desktop
  (`touchscroll.py`, foreground process detection, two injected contacts moved
  with finger deltas, released on lift) because OpenCode ignores wheel events
  during active touch; other apps stay on the wheel worker. Re-added the
  swallowed-gesture startup warning with conflict list and suggested
  three-finger remapping plus Open Input Gestures button. 55 tests pass.

## Open

- Test the synthetic precision touchpad backend in OpenCode Desktop and Brave
  on the Yoga: smoothness, direction, speed, contact range clamping on long
  drags, glide, Mouse Echo interaction and fallback when unavailable.

- Test the coalesced follow queue in OpenCode Desktop and Brave on the Yoga:
  check lift-to-glide delay and `follow=`/`uiaMs=` diagnostics; decide whether
  an adaptive throttle is needed if a single `SetScrollPercent` call is slow.

- Reproduce the reported scroll stop after pinch and flicks in OpenCode
  Desktop with the new session diagnostics; inspect backend, UIA failures and
  pointer nudge state, then fix the cause.

- Test the scroll position tone on the Yoga in Brave, File Explorer and
  Settings; tune base frequency, tone length and amplitude if needed.
- Test 0.5.0 on the Yoga: pinch zoom in Brave and Photos, two-finger tap, double
  tap (NVDA menu), triple tap, tap-and-hold.

- Translations: register the add-on in the Crowdin l10n project and add the
  `CROWDIN_TOKEN` repository secret so the weekly `Crowdin l10n` workflow can
  sync translations. Re-enable the workflow in GitHub Actions if it is disabled
  after 60 days without repository activity.
- Test which other apps honour the horizontal wheel (Brave works). Keep the
  add-on docs in step with the results.
- Word navigation on touch: two-finger left/right now scrolls sideways. Decide
  whether word navigation should move to another gesture, for example
  three-finger left/right, and record the choice in the NVDATouch folder.
- Test on the ThinkPad L13 Yoga: Brave, File Explorer, Settings, Telegram, including the screen edges for exploration.
- Verify the logged velocity and tick count and tune `PIXELS_PER_TICK` and `followPixelsPerTick`.
- Check whether Brave honours partial wheel deltas; if not, use the full notch option.
- Downgrade the `NaturalScrolling:` log lines from info to debug once tuning is done.
- Verify that `enhancedTouchGestures` synth settings touch mode is not captured and that load order is irrelevant.
- Track nvaccess/nvda#19973 (touch keyboard on the lock screen not routable).
  If fixed upstream, revisit the lock-screen touch release and the silent PIN.
- Publish to the NVDA Add-on Store once the add-on feels right.
- Consider proposing kinetic touch scrolling upstream to NV Access.
