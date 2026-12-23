# Feature: the list is not grouped by directory

Issue [#97](https://github.com/notmarkopadjen/muxway-midp/issues/97),
pairing with the core's
[#511](https://github.com/notmarkopadjen/muxway/pull/511). The owner
decided the rule on 2026-12-22 and gave the go-ahead for this client's
issue on 2026-12-23; the issue is the approved plan, written out here.

## 1. Goal

The core's guideline (§1.3, *directory*) no longer groups the pane list
by directory: every row says its own. This client has ordered a host's
rows by project since
[#71](https://github.com/notmarkopadjen/muxway-midp/issues/71): a
directory's panes pulled together, the panes without one last. On a
real listing that order tore a window's panes apart and said less than
it moved. It goes; the rows stand in the order the listing gives.

Out of scope: a path column or a longer path on the row (the screen is
a dozen rows of a few words; the folder after the name is this
client's way of saying the directory), the colour and how it is
drawn, the talk group's frame, the 1.0 build's list (it never had the
order, the folder or the colour), the other clients.

## 2. Design

`Muxway.fill` builds the 2.0 build's list host by host. Between
picking a host's rows and laying a talk group's rows together it
called `Talk.projects` to reorder them by directory. That call and the
function are removed. Nothing else changes shape: the row's label
(write mark, kind mark, name, folder, status), the bar in the
directory's colour and the talk edge are as they were.

```mermaid
flowchart LR
    L["a host's rows, listing order"] --> T["a talk group's rows together,<br/>behind its first row, edge column"]
    T --> S["the row: hue bar, edge, write mark, kind mark, name, folder"]
```

What a row says of its directory, as found before the change:

| | 2.0 build | 1.0 build |
|---|---|---|
| folder after the name | every row the hub told a directory | none (as the guideline says: 2.0 only) |
| mark | a bar in the colour, every row with a colour; an empty image for a row without one, not the guideline's faint `│` | none |

So on the 2.0 build every row with a directory already has both, and
nothing is added. The two gaps (no faint mark for a pane without a
directory; nothing on the 1.0 build) are older than this change and
are noted on the issue, not built here.

## 3. Protocol and API changes

None. The same text listing is read, in the same columns.

## 4. Security analysis

- Nothing is gained by abusing an order. No request, grant or stored
  value changes; less code reads the directory column than before (it
  is no longer compared, only cut to its folder and shown).
- A read-only token is told no directory and no colour, as before, and
  its list is unchanged (S38).
- A relay that forges the colour or the directory column can paint a
  bar or change a folder's text on a row and no more; it can no longer
  move a row (S37 stays as it is).
- Nothing new is logged. No dependency.
- The relay path (MIDP 1.0, plain HTTP to the user's own relay) is
  untouched: the 1.0 build has none of this code.

## 5. Privacy check

Fixtures are the synthetic panes of the test environment; the pages
use `alice-laptop` and made-up folders.

## 6. Test plan

| # | Test | Kind | Expected |
|---|------|------|----------|
| S38 | A reader's list: told no directory | e2e-security | Rows bare, in the listing's order, no colour, no folder in the trace (unchanged but for its title) |
| S37 | A forged colour or `done_at` column | e2e-security | Unchanged |
| F55 | Four panes: a directory, none, another, the first again | UI (`midp2`; `midp1` listing order as before) | Rows in the listing's order, the directory's two panes apart and both in its colour, the pane without one second and unmarked; a pin followed on both; the fourth row opens the fourth pane; screenshots `listing-order`, `pinned`, `overlay` |
| U06 | The `projects_*` cases | unit | Removed with the function |
| - | The whole suite on both builds | all | Green; the MIDP 1.0 check passes |

## 7. Documentation

`docs/features/pane-view.md` (the section on the directory, its
example and diagram, the security paragraph), `docs/ARCHITECTURE.md`,
`docs/testing.md`, `README.md`, the link in `docs/features/new-panes.md`.

## 8. Implementation steps

1. `Muxway.fill` without the order by project; `Talk.projects` and its
   unit cases removed; F55 rewritten; the pages; version 0.16.0.

---

## Review (after implementation)

- [x] Diff matches the plan, deviations explained here
- [x] Security rules (AGENTS.md section 2) hold
- [x] Privacy check passed: `scripts/prepush-check.sh` clean and diff read
- [x] Docs and diagrams updated

Deviations: none.

## Test run

[Run 20261223-125020-4ebb98b](https://github.com/notmarkopadjen/muxway-midp/issues/99): **passed**, 363 tests, 0 failed,
2 passed on retry (S05 and S42 on the wide-screen profile), at
`4ebb98b`, the commit with the change. Local run; the logs and the
screenshots are in its run directory on the machine that ran it.

A full run before it, with three workers while the machine was busy
with other suites, was red by one test: F27 picked another menu entry
than the inbox, twice (16 more passed on retry, the same kind of
slip). F27 passed when run alone on the same build, and in the run
above. None of them reads the list's order.
