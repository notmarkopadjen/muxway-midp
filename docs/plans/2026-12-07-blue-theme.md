# Feature: a blue theme

## 1. Goal

On an S60 phone the pane view sits between the phone's own title bar and
soft key bar, and those are blue. Amber on black between two blue bars
looks like a foreign window. A fourth theme, **Blue**, gives the canvas a
flat deep-blue ground and a pale ink, so the app reads as part of the
phone it runs on (AGENTS.md section 4: respect the device).

Out of scope: the lists, forms and menus (the phone draws those in its own
theme already), the MIDP 1.0 build (monochrome, `Ui.THEME` is false), any
gradient or picture of the phone's skin, and the other clients.

## 2. Design

`Theme` gets a fourth entry. Nothing else changes shape: Settings lists
`Theme.NAMES`, `Prefs` stores the index, `PaneView` reads `theme.bg` and
`theme.ink`.

| | Amber | Green | Paper | **Blue** |
|---|---|---|---|---|
| ground | `0a0603` | `050806` | `f1ead8` | `123a8c` |
| ink | `ffb000` | `39ff14` | `1f2a1f` | `e6eeff` |
| directory hues | dark set | dark set | paper set | dark set |

`e6eeff` on `123a8c` is about 9:1; white is kept for the guideline's
*bright*, a waiting pane's name on the clients that draw one. The overlay's rows stay what they are on
every theme, ink and ground exchanged. Two of the twelve directory hues
(`azure`, `blue`) come to about 3:1 on this ground: enough for the bar
they are drawn as, and they are never text.

The name is **Blue**, not a maker's or a system's name.

The core's `docs/ui-guideline.md` had amber, green and paper for every
client. **Decided by the owner on 2026-12-07: Blue goes into the
guideline**, as a fourth column of the token table (section 1.5) with
every token filled in, so another client that takes it draws the same
blue. That is a pull request in the core repository, opened with this
one; this client is the first to have the theme.

```mermaid
flowchart LR
    S[Settings: Theme] --> P[Prefs: index 0..3]
    P --> T[Theme: ground, ink, hue set]
    T --> V[PaneView.paint]
```

## 3. Protocol and API changes

None. The theme is a setting on the phone.

## 4. Security analysis

- Nothing is gained by abusing a colour. No request, grant or stored
  secret changes.
- A stored theme index from an older or newer install is read as today:
  out of range falls back to the default (to be checked in `Prefs`, test 1).
- Nothing new is logged; the trace says `Theme 3`.
- No dependency.
- The relay path is untouched: the feature makes no request.

## 5. Privacy check

Colours and a word. The screenshot is taken in the test environment, of
the synthetic pane.

## 6. Test plan

| # | Test | Kind | Expected |
|---|------|------|----------|
| U06 | A stored theme index outside the list, above and below | unit | Clamped to a theme that exists; index 3 reads as Blue |
| F43 | Pick Green, Paper, Blue in Settings, open a pane; the overlay on Blue; restart | UI (`midp2`, `e90`) | Trace `Theme 3`; screenshot `blue.png` is mostly the ground `123a8c`, `blue-overlay.png` has rows of the ink `e6eeff`; Blue is kept across the restart |
| - | The MIDP 1.0 build | build | No theme code in it; `check-midp1.sh` passes |

## 7. Documentation

`docs/features/pane-view.md` (the themes); the README and the
architecture page where they list the themes; the core's
`docs/ui-guideline.md` (its own pull request).

## 8. Implementation steps

1. `Theme`: the fourth entry; `Prefs`: the clamp follows the list.
2. F43 and the unit tests.
3. The pages; the core's guideline in its own repository.

---

## Review (after implementation)

- [x] Diff matches the plan, deviations explained here
- [x] Security rules (AGENTS.md section 2) hold
- [x] Privacy check passed: `scripts/prepush-check.sh` clean and diff read
- [x] Docs and diagrams updated

Deviations:

- **The ink is `e6eeff`, not white**, so that the guideline's *bright*
  has somewhere to go; about 9:1 on the ground.
- **The guideline has it.** Decided by the owner after the plan was
  shown; the core's pull request carries the column.
- **No pixel check of the ink in the pane's own screenshot.** The
  emulator smooths its letters, so few pixels of a row are exactly the
  ink; F43 checks the ground there and the ink on the overlay's filled
  rows.

## Test run

[Run 20261207-205924-dee6a43](https://github.com/notmarkopadjen/muxway-midp/issues/78): **passed**, 353 tests, 0 failed, at
`dee6a43`, the commit that was merged. Local run; the logs and the
screenshots are in its run directory on the machine that ran it.

Two full runs before it were red by menu picks that slipped while the
machine was busy with other suites: F38, S39 and F58 in the first, S24
in the second. Each of the four passed when run alone on the same
build, and none failed twice.
