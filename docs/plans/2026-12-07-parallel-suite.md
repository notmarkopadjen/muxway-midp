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

## 7. Documentation

`docs/testing.md`: workers, the shares, the menu's wait, a diagram.

## 8. Implementation steps

1. `run_one`, the shares, the worker, the parent in `run.py`; `-j` in
   `scripts/e2e.sh`.
2. `Phone.screen`, `Phone.settle`, the menu's wait.
3. Docs; a full run.

---

## Review (after implementation)

- [ ] Diff matches the plan, deviations explained here
- [ ] Security rules (AGENTS.md section 2) hold
- [ ] Privacy check passed: `scripts/prepush-check.sh` clean and diff read
- [ ] Docs and diagrams updated

## Test run

Link to the recorded run: result, commit, logs, screenshots.
