# Feature: the Nokia E90's wide screen as a target

## 1. Goal

The owner has ordered a Nokia E90 Communicator: S60 3rd Edition FP1, Symbian
OS 9.2, MIDP 2.0 / CLDC 1.1, with an 800x352 inner screen and a full
keyboard. It is the first target where a pane can be read at terminal width
rather than through a peephole, and the existing MIDP 2.0 build should run on
it unchanged.

This feature proves that claim and fixes what it breaks. The pane view
already measures its own grid (`src/muxway/PaneView.java`: `cols` from
`font.charWidth('M')`, `rows()` from `height / font.getHeight()`, behind a
`measured()` gate), so the work is a third geometry in the emulator suite,
a pass over what silently assumes a small screen, and the documentation.

The suite proves geometry-independence. It cannot prove the grid: the
emulator's font metrics are not the phone's, so the real column count is
whatever the device reports. The app therefore traces its measured grid, so
that when the phone arrives the owner reads the true `cols x rows` off the
trace instead of guessing.

**Out of scope,** each its own feature if ever wanted: a native Symbian
client; a bitmap font shipped in the JAR; any change to the MIDP 1.0 build;
the Series 80 (9300/9500) 640x200 geometry; bridging Telegram, WhatsApp or
Teams.

## 2. Design

No new screen and no new protocol. Three parts.

**A third geometry in the harness.** `tests/e2e/harness.py` maps a profile to
a JAR and an emulator device (`harness.py:558`, `:565`). A new profile `e90`
reuses `out/muxway.jar` with a new device:

```mermaid
flowchart LR
    subgraph profiles
      A["midp1"] --> A1["muxway1.jar"] --> A2["device n96x65<br/>96x65"]
      B["midp2"] --> B1["muxway.jar"] --> B2["device default<br/>176x176"]
      C["e90 (new)"] --> C1["muxway.jar<br/>(same build)"] --> C2["device e90 (new)<br/>800x352"]
    end
    A2 & B2 & C2 --> E["microemulator on Xvfb"] --> S["screenshots + trace"]
```

`e90` is a device, not a build: it is the same JAR as `midp2`, so nothing in
`scripts/build.sh`, `manifest/` or `profiles/` changes.

**The device descriptor.** `tests/device/e90/device.xml`, modelled on
`tests/device/n96x65/device.xml`, with the display rectangle and paintable at
800x352. The emulator's own `resizable` device is not usable: it declares no
soft keys at all (its buttons are `LEFT`, `RIGHT`, `UP`, `DOWN`, `SELECT` and
the keypad, with empty shapes), and this app's menus live on the soft keys.
The default skin's artwork cannot hold an 800x352 paintable either, so the
device needs a skin of its own, large enough, with clickable soft-key shapes
whose coordinates go into `SKINS` in `harness.py`.

That skin is generated, not drawn by hand: `tools/draw.py` already writes
one-bit PNGs with nothing but Python, and gains an E90 test skin beside the
icon and the wait bar. Synthetic, in the repository, no third-party asset.

*Risk and fallback.* If a hand-written skin proves fiddly, the fallback is to
drive the soft keys by keystroke rather than by click for this device only.
That is a harness change, not an app change, and the plan's step order puts
the device first so this is known early.

**What the app changes.** As little as the tests allow. One addition is
certain:

```mermaid
stateDiagram-v2
    [*] --> unmeasured: view opened
    unmeasured --> unmeasured: paint, no rows of its own
    unmeasured --> measured: first full paint measures width/height and the font
    measured --> measured: paint rows, wrap to cols
    note right of measured
      new: trace "grid: <cols>x<rows>" once,
      so the physical device reports its own grid
    end note
```

The rest is driven by what the 800x352 run shows. Three candidates are known
in advance and are decided by test, not by assumption:

1. The inbox cuts rows at 64 characters (`docs/features/inbox.md`). On an
   80-plus column screen that is an arbitrary limit. **Question for the
   owner:** should the cut become the measured width, or stay 64 so every
   client agrees? The plan assumes *stay 64* unless you say otherwise, since
   a shared cut is easier to reason about across clients.
2. `Ui.LINES = 120` sets how many pane lines a read asks for. The count is
   fine at 22 rows, but each line is now up to six times wider, so a read
   costs roughly six times the bytes. That matters on a phone tethered to a
   metered hotspot. The plan does **not** change it: it measures the real
   payload in the run and records the number, so the decision has data.
3. The wait-bar frames (`res/wait*.png`) are fixed-size one-bit images. On a
   large screen they may sit wrongly or look lost. Checked by screenshot.

## 3. Protocol and API changes

None. The same `GET /v1/...` text-mode requests as the MIDP 2.0 build makes
today, the same pinned protocol version. No JAD or manifest change: the E90
runs the published `muxway.jar`.

## 4. Security analysis

- **What an attacker gains if abused:** nothing new. No endpoint, grant,
  field or stored value is added. The attack surface is the same bytes from
  the same hub, rendered into more cells.
- **Authentication and authorisation:** unchanged. The same client token with
  the same read and write grants; no new capability is requested.
- **Input crossing a trust boundary:** pane content, pane names, lens rows
  and inbox text, exactly as today, but now at a width that has never been
  tested. A wider grid changes wrapping and clipping arithmetic, which is
  where an over-long or hostile row could overflow a row buffer or escape its
  clip. Covered by tests 1 and 2 below, at the new geometry.
- **What is logged:** the new trace line carries two integers, `cols` and
  `rows`. It carries no pane content, no name, no token. It is emitted only
  under the existing `Muxway-Trace: 1` mode, which is already a test-only
  switch, and is asserted content-free by test 3.
- **New dependencies:** none. The device descriptor and its skin are
  generated in-repository; the emulator and its version are unchanged.

## 5. Privacy check

`tests/device/e90/device.xml` and the generated skin carry no host, person,
number or identifier: the device is named `e90` after a public product and
its geometry is a published specification. Screenshots come from the suite's
throwaway tmux server and test hub, as every run does. No real pane content,
shell history or transcript appears in the device, the tests, the docs or the
screenshots. `scripts/prepush-check.sh` runs before the push.

## 6. Test plan

Security first. `e90` means the new 800x352 device running `out/muxway.jar`.

| # | Test | Kind | Expected |
|---|------|------|----------|
| 1 | A pane row far longer than the screen, and one of pure box-drawing and control bytes, at 800x352 | e2e-security | Rows are wrapped or clipped to the measured width; nothing is drawn outside the clip; no exception in the emulator log |
| 2 | A hostile pane name and lens row (very long, newline and escape bytes) on the wide list and the pinned rows | e2e-security | Name clipped to its column, no escape reaches the canvas, pane stays usable |
| 3 | The trace at 800x352 holds the grid line and no pane content | e2e-security | `grid: <cols>x<rows>` present; no pane text, name or token anywhere in the trace |
| 4 | The measured grid matches the device | e2e | Traced `cols x rows` is consistent with 800x352 and the emulator's monospace metrics, and is at least the `midp2` grid in both axes |
| 5 | Pane view, list, inbox, messages and an alert at 800x352 | e2e-ui | Each screen fills the width, is bottom-aligned where it should be, and is readable; screenshots `e90-pane.png`, `e90-list.png`, `e90-inbox.png`, `e90-messages.png`, `e90-alert.png` |
| 6 | The wait bar and the warm-up on a wide screen | e2e-ui | Wait frames are placed sanely, not clipped or stranded; screenshot `e90-warmup.png` |
| 7 | A representative slice of the existing suite re-run under `e90` | e2e | Same assertions pass as under `midp2`; the chosen ids are recorded in the run |
| 8 | Bytes per pane read at 800x352 vs 176x176, recorded not asserted | e2e | The run's summary states both numbers, for the `Ui.LINES` decision |

Test 7 is a slice, not the whole suite: a third full profile would grow every
run by half again for geometry that most tests do not exercise. The slice is
the geometry-sensitive tests plus the smoke path, and the plan's review notes
which ids were chosen and why.

## 7. Documentation

- `docs/features/pane-view.md`: a short section on how the grid is measured
  and what a wide screen changes. Keep the existing diagrams; add one only if
  the measurement needs it.
- `docs/features/install.md`: the E90 among the devices, and the two things
  that bite on a phone used over a hotspot, neither of which is currently
  written down: pinning the MIDlet's access point so it stops asking, and
  that the hotspot must be on 2.4 GHz with WPA2, since this phone is
  802.11 b/g with no WPA3. The TLS-terminating relay stays required.
- `docs/testing.md`: the `e90` profile, its device, and how to run it
  (`scripts/e2e.sh --profile e90` or the chosen spelling).
- This plan's Review and Test run sections, filled in.

## 8. Implementation steps

Each step builds and passes the suite on its own.

1. `tests/device/e90/device.xml` plus the generated skin in `tools/draw.py`;
   bring the emulator up on it by hand and confirm soft keys and clicks.
2. Harness: the `e90` profile, its `SKINS` entry, and its `PANE_MENU` /
   `PANES_MENU` rows (the same menus as `midp2`).
3. The grid trace in `PaneView`, and test 4 for it.
4. Security tests 1-3 at the new geometry; fix what they find.
5. UI tests 5 and 6 with their screenshots; fix what they show.
6. The suite slice, test 7, and the byte measurement, test 8.
7. Documentation, step 7 above.
8. Run the whole suite on all three profiles, record the run as a
   `test-run` issue, fill in this plan's Review and Test run, open the PR.

---

## Review (after implementation)

- [x] Diff matches the plan, deviations explained here
- [x] Security rules (AGENTS.md section 2) hold: no endpoint, grant, field
      or stored value is added, and the same token with the same grants
      reads the same bytes into more cells. The one new line of output is
      two integers under the existing trace switch, asserted content-free
      by F53 and by the run's own log search (S99).
- [x] Privacy check passed: `scripts/prepush-check.sh` clean and diff read.
      The device is named after a public product, its geometry is a
      published specification, and its skin is generated. The stock
      device's credit for cellphone artwork was dropped from the copy,
      because this device uses none of that artwork.
- [x] Docs and diagrams updated

Deviations and measurements:

- **The grid is shown, not only traced.** The plan said the app would
  trace its grid so the owner could read it off the trace when the phone
  arrives. That was wrong: `Trace` writes to standard output, which on a
  handset goes nowhere. The grid is therefore also drawn in the foot of
  the overlay, after the scroll position, where `#` shows it on the phone
  itself; the trace carries it as well, for the tests. Both are behind
  `Ui.GRID`, so the 1.0 build has neither.
- **The 1.0 JAR got smaller.** With `Ui.GRID` false ProGuard drops
  `grid()` and both of its call sites, so `muxway1.jar` went from 30680 to
  **30675 bytes**, 45 under the cap.
- **The measured grids.** `35x14 in 176x176` on the emulator's default
  screen, `160x29 in 800x352` on the wide one. The columns are the host
  JVM's monospace face, not a handset's: the phone will say its own.
- **The handset's own grid (2026-12-07).** The E90 arrived and the foot of
  its overlay says `57x12` on the inner screen and `21x12` on the cover
  screen, not `160x29`. Its face is proportional and larger than the
  emulator's, so the columns are a floor: a row of prose holds about
  ninety characters inside and about thirty on the cover. Twelve rows of
  about ninety is still a terminal's width read uncut, which was the
  point of the target, but a full screen is about a quarter of what the
  emulator showed, and the `Ui.LINES` sum above should be redone with
  these numbers. Both screens were read by eye off the phone; no test
  can reach them.
- **`Ui.LINES` was left alone, as planned.** A pane read in these tests
  carries only the fixture's rows, so the run measured no meaningful
  difference in bytes; the number to watch is rows times columns, and at
  160 columns a full screen is about 4.6 times the default device's. The
  decision stays open until the phone is on a metered link.
- **The inbox keeps its 64-character cut.** The wide screenshot shows
  rows far short of it (`? test-pane (bash): deploy?`), so the cut costs
  nothing visible and every client still agrees on it.
- **The slice swapped one test.** F14 was dropped from the wide device and
  F21 put in its place: F14 scrolls, and its fixture is 24 rows against a
  29-row screen, so there was nothing to scroll. F21 reads the same lens
  without scrolling. The wide slice is S05, S09, F07, F15, F21, F26, F35,
  F48 and F53.
- **Three defects the wide screen found**, two of them in the device and
  one in a test:
  1. A `<paintable>`'s x and y are relative to the display rectangle, not
     to the skin. Written as absolute, the canvas sat ten rows low and its
     last nine were covered by the soft keys' labels, which clipped the
     overlay's foot to four pixels of twelve.
  2. Replacing the stock device's buttons with plain rectangles dropped
     each key's `<chars>` table, so the emulator had nowhere to map a typed
     letter: `seq 2 60` reached the reply box as `260`. The tables are
     taken from the stock device and the shapes are this skin's.
  3. F14 looked for the session name to prove the rule was hidden, but the
     banner's own path row carries that name and is not a rule. It was
     only ever off screen because every screen was short.
- **Two harness limits the plan did not foresee**: `Xvfb` was started at
  800x600, too small for this device's window, and a screenshot was
  cropped to a hard-coded 226x300. Both are per-device now.
- **A test that was already flaky.** F35 failed once on the *default*
  screen with the menu's fourth pick landing on `Desk`, and passed on the
  wide one in the same run; it passed on both when run again. That is the
  known menu-pick slip under load, older than this feature.

## Test run

The whole suite on all three profiles, at `16d676a` against core `491cb2b`,
JDK 1.8.0_514, tmux 3.6, Linux x86_64:

**292 tests, 0 failed** — 81 `midp2`, 45 `midp1`, 9 `midp2@e90`, the rest
unit and build checks. Run `20261202-080208-16d676a`, recorded as issue
[#68](https://github.com/notmarkopadjen/muxway-midp/issues/68).

The wide slice, every one of it green:

| Test | What it has to say about the screen |
|---|---|
| S05 | a hostile answer (1 MiB, bad UTF-8, control characters) is survived at any width |
| S09 | a forged title is still cut, on a screen with room to show it whole |
| F07 | rows are asked for unwrapped and wrapped to the screen that is there |
| F53 | the grid is measured, not assumed: `160x29 in 800x352` |
| F15 | the keypad still scrolls back, over sixty rows where twenty-nine fit |
| F21 | the lens is picked by the program, not by the width |
| F26 | the inbox lists what waits, oldest first, unchanged |
| F35 | Messages reads the same, and a typed row still opens its pane |
| F48 | an empty pane view shows the warm-up, never another screen's leftovers |

F53 prints its measurement into the log, so the run says what the screen
came to:

```
grid on e90: 160x29 in 800x352, 2 characters in the last pane read
```

Against `midp2` on the default screen the same test reads `35x14 in
176x176`, and on `midp1` nothing at all: `Ui.GRID` is false there and
ProGuard drops both the method and its callers. That is the proof the
feature wanted — one source, three geometries, no geometry written down
anywhere in it.
