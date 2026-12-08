# Feature: the suite in parallel workers, and menus that wait for the screen

## 1. Goal

A full run of the end-to-end suite took 45 to 50 minutes, one emulator at
a time, and on a busy machine some runs failed by a menu pick that
slipped: F38, S39, F58, S24, F42 and F64 in the four runs of 2026-12-07,
each passing alone. A feature's final run, recorded for its pull request,
then needed a second full run.

Run the emulator tests in parallel workers, and make the menu picks that
slipped wait for the menu on screen. Out of scope: the app, the tests'
own checks, CI's machine.

## 2. Design

- `tests/e2e/run.py -j N` (and `scripts/e2e.sh -j N`): N worker
  processes, each with an Xvfb of its own. Default three, one fewer than
  the cores below four.
- Shares by time: the newest earlier run's `summary.md` gives each test's
  seconds; longest first to the least-loaded share; 40 s for a new test.
  Within a share the suite's order.
- The parent runs the unit tests, starts the workers two seconds apart,
  gathers results, screenshots and the run's tokens, searches every log
  for the tokens (S99) and writes one run directory and report.
- A worker that dies: each of its tests without a result is a failure.
- `-j 1` is the run of today, in one process.
- `Phone.menu`: capture the phone's pixels, press the soft key, wait
  until the screen differs and three captures in a row are alike, then
  the Downs. A menu that never comes is a failure that says so.

```mermaid
flowchart LR
    P[run.py -j 3] --> U[unit tests]
    P --> S[shares by the last run's times]
    S --> W1[worker 1]
    S --> W2[worker 2]
    S --> W3[worker 3]
    W1 --> G[gathered in the parent]
    W2 --> G
    W3 --> G
    G --> L[S99: every log searched for the tokens]
    L --> O[one run directory]
```

## 3. Protocol and API changes

None.

## 4. Security analysis

- Tests still never touch a real machine; each worker's hubs, agents,
  tmux servers and ports are as private as one process's were.
- The tokens a worker made go back to the parent for S99 through a file
  in a private directory (0700, the file 0600), removed at the end, never
  through the run directory, which is linked from the recorded run.
- S99 still sees every log: the parent searches the whole run directory
  for every worker's tokens.
- No new dependency: Python's standard library.

## 5. Privacy check

No machine, name or secret in the change. The run directory stays out of
git as before.

## 6. Test plan

| # | Test | Kind | Expected |
|---|------|------|----------|
| 1 | The six tests that slipped, `-j 3` | e2e | Pass |
| 2 | The whole suite, `-j 3` | e2e | Green, about half the time of a run in one process; the report holds every test's screenshots |
| 3 | S99 in a parallel run | e2e-security | Finds the tokens of every worker (checked by reading the gathered list's length against the tests that made tokens) |
| 4 | A test that fails once, one that always fails | e2e | `pass on retry`; a failure with both messages |

## 7. Documentation

`docs/testing.md`: workers, the shares, the menu's wait, a diagram.

## 8. Implementation steps

1. `run_one`, the shares, the worker, the parent in `run.py`; `-j` in
   `scripts/e2e.sh`.
2. `Phone.screen`, `Phone.settle`, the menu's wait.
3. Docs; a full run.

---

## Review (after implementation)

- [x] Diff matches the plan, deviations explained here
- [x] Security rules (AGENTS.md section 2) hold
- [x] Privacy check passed: `scripts/prepush-check.sh` clean and diff read
- [x] Docs and diagrams updated

Deviations, from four full runs in three workers (about 15 minutes each,
against 45 in one process; 7, 10, 3 and 2 failures of 353):

- **Waiting for the menu was not enough.** Under three workers Down keys
  were dropped after the menu was up, a list refreshing was taken for
  the menu, and a menu sometimes came up with no entry chosen. The menu
  now waits for the screen at rest and then for the soft keys' labels;
  each Down is the skin's button, counted by the chosen entry's bar
  moving (or the list scrolling under it), and clicked again if nothing
  moved. Every `Up` and `Down` of a test presses the same way, except in
  the two Settings forms.
- **F45's last pick never tested what it said**: it met the host's line
  and an alert, and passed by matching the Confirm of an earlier step.
  It now chooses a pane first and reads only what comes after.
- **Retries.** Even then a screenshot showed Back chosen and Keys opened:
  the emulator itself, under load. **Decided by the owner on
  2026-12-08**: each emulator test that fails runs once more alone after
  the others, and a pass then is shown as `pass on retry` everywhere the
  run is shown. Checked with a test that fails once (shown as `pass on
  retry`) and one that always fails (a failure with both messages).
- **The emulator gets 60 s to start** instead of 30.
- **S99 in a parallel run**: the parent prints how many tokens the
  workers handed back (489 in a full run) before searching the logs.

## Test run

[Run 20261208-092918-26cf5ba](https://github.com/notmarkopadjen/muxway-midp/issues/84): **passed**, 353 tests, 0 failed,
none on retry, at `26cf5ba`, in three workers: 15 min 34 s. Local run; the
logs and the screenshots are in its run directory on the machine that ran
it.
