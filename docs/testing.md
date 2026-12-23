# Testing

End-to-end tests are the main line of defence, and security tests come
first. See AGENTS.md section 6 for the rules; this page describes the
mechanics.

## Test environment

Tests never touch a real machine. Each run starts its own tmux server on a
private socket, a test hub and a test host agent on loopback with throwaway
certificates and tokens, and synthetic panes. Nothing from a developer's own
environment is read: the test agent runs with a `HOME` and a `PATH` of the
run's own, since it offers its user's home directory and lists the AI CLIs
it finds installed, and a test that wants either makes a home under the
run's directory and stand-in scripts named after the CLIs. A test of [images](features/images.md) gives the
agent an inbox under the run's directory and the emulator a phone memory
of its own (the file API implementation of the emulator's project, rooted
under a throwaway home) holding a synthetic JPEG; the emulator has no
camera, so that route is tested on a phone.

## A run

```mermaid
flowchart LR
    S[start run] --> E[throwaway tmux, hub, agent]
    E --> T[tests: security first, then features, then UI]
    T --> D[run directory: summary, logs, screenshots]
    D --> R[record the run]
```

Every run writes `test-runs/<timestamp>-<commit>/` (ignored by git):

| File | Content |
|---|---|
| `summary.md` | date, commit, environment, totals, result per test |
| `results.xml` | JUnit XML, for tools |
| `logs/<test>/<component>.log` | full log of hub, agent, relay and emulator per test |
| `screens/<test>/<build>/<step>.png` | UI tests: a screenshot per step and on failure |
| `report/index.html` | HTML report of the run |

UI tests drive the app itself in the microemulator on a headless X display
(Xvfb), with clicks and key presses sent by xdotool and screenshots taken by
ImageMagick; the app's own trace of what reaches the screen is what the
tests read. There is no browser and no Playwright here.

## Recording runs

Every run on `main`, and each feature's final run, is recorded as a **test
run**: a GitHub issue labelled `test-run`.

- Title: `Run <run id>: <passed|failed> @ <commit>`, labels `test-run` and
  `run:passed` or `run:failed`.
- Body: result, commit, totals, a link to the workflow run whose artifacts
  hold the logs and screenshots, then the run's `summary.md`.
- A green run is closed at once; a red one stays open until the fix lands
  and links back to it. The issue list filtered by `label:test-run` is the
  run history.

`scripts/record-run.sh <run directory>` creates the entry. CI calls it after
every run outside pull requests; a local run can be recorded by hand.

In CI each run also gets a **check run** with a per-test table and failure
annotations on the commit (the test-reporter action reading
`results.xml`), and its run directory is kept as a workflow artifact for 90
days.

```mermaid
sequenceDiagram
    participant CI as CI workflow
    participant E as scripts/e2e.sh
    participant GH as GitHub
    CI->>E: run suite
    E-->>CI: test-runs/id/ (summary, results.xml, logs, screens)
    CI->>GH: upload run directory as artifact
    CI->>GH: check run from results.xml
    CI->>GH: issue "Run id: result @ commit" (closed if passed)
```

## This repository

`scripts/e2e.sh` builds both apps with `scripts/build.sh`, builds the hub
and agent from the core checkout (`MUXWAY_CORE`, default `../muxway`),
fetches the microemulator once into `lib/` (verified by SHA-256), and runs
`tests/e2e/run.py`, which runs every test on both builds: `midp1`
(MIDP 1.0 on a 96x65 monochrome skin, `tests/device/n96x65`) and `midp2`
(MIDP 2.0 on the emulator's default screen). `scripts/e2e.sh S04 F08` runs
chosen tests.

### Workers

`scripts/e2e.sh -j N` shares the emulator tests out among N worker
processes; without `-j` there are three, or one fewer than the machine's
cores where it has fewer than four, and `-j 1` runs them one after
another in one process. Each worker starts an X display of its own, and
every test already has its own hub, agent, tmux socket, relay and ports,
so nothing is shared but the machine. The shares are of about equal time:
each test's duration in the newest earlier run directory decides where it
goes, longest first to the share with the least so far (40 seconds for a
test that run did not have). Within a share the order is the suite's,
security first. The unit tests and the search of every log for the run's
tokens run once, in the parent, after the workers; the run directory,
`summary.md`, `results.xml` and the report are one, as for a run in one
process. A worker hands its results back through a file in a private
directory of the parent's (mode 0700, removed at the end), since the list
it hands back holds the run's tokens for that search: never through the
run directory. A worker that dies leaves each of its tests without a
result, and each is a failure.

```mermaid
flowchart LR
    P[run.py -j 3] --> U[unit tests]
    P --> S[shares by the last run's times]
    S --> W1[worker 1: Xvfb, its tests]
    S --> W2[worker 2: Xvfb, its tests]
    S --> W3[worker 3: Xvfb, its tests]
    W1 --> G[results, screenshots, tokens back to the parent]
    W2 --> G
    W3 --> G
    G --> L[search every log for the tokens]
    L --> O[summary.md, results.xml, report]
```

A menu is picked by index, so a Down pressed before the menu is on screen
lands on the first entry, or on none. The emulator brings a screen up on
a thread of its own, and on a busy machine (three workers, or another
repository's suite beside this one) that takes longer than any fixed
pause once did. So `Phone.menu` watches the screen:

- it waits for the screen to be at rest (three captures alike), presses
  the soft key, and waits for the soft keys' labels to change: the menu's
  are Back and Select, and nothing else on screen touches that strip;
- each Down is a click on the skin's own Down button, which the emulator
  takes whatever window has the X focus, and counts only once the black
  bar of the chosen entry has moved, or the entries have scrolled under
  it in a list longer than the screen; a Down that moved nothing is
  clicked again, twice at most; a menu that came up with no entry chosen
  gets one Down that is not counted;
- a screenshot `menu-<index>` shows where the pick stood before Select.

`Phone.key("Up")` and `Phone.key("Down")` press the same way, again while
the screen does not change; in a form, where a Down may change nothing to
be seen, tests pass `confirm=False`.

Even so, on a loaded machine the emulator now and then acts on another
entry than the one it draws: a screenshot has shown Back chosen and Keys
opened. So **each emulator test that fails runs once more, alone, after
all the others** (decided by the owner on 2026-12-08). One that passes
then counts as passed and says so everywhere the run is shown: `pass on
retry` in `summary.md` and in the recorded run, the totals line counts
them, the report shows the first failure's message and both tries'
screenshots, `results.xml` keeps the message as the test's output. One
that fails again is a failure with both messages. Unit tests are never
retried.

A build and a screen are two different things, and a test says so: a
profile is either a build, `"midp2"`, or a build on another screen,
`("midp2", "e90")`. The second runs the same `muxway.jar` on
`tests/device/e90`, an 800x352 display, the inner screen of a Nokia E90
Communicator, where a pane is read at terminal width. Only the tests that
have something to say about the screen ask for it; the rest would spend the
time twice over for nothing. A test that asserts a geometry reads
`phone.device`, never the profile, because the grid belongs to the screen
and not to the build.

That device's skin is no artwork, only the screen's box and one box per
button, and `tools/draw.py` generates it beside the descriptor. The font
table is the same as the other devices', so a grid measured on one can be
compared with a grid measured on another. What the table cannot do is
predict a real phone: the emulator's monospace face is the host JVM's, not
the handset's, so the suite proves that the app takes the screen it is
given, and the phone itself says how many columns that is.

| Suite | Where | What |
|---|---|---|
| build check | shell | `scripts/check-midp1.sh`: every Java ME member the MIDP 1.0 JAR references exists in MIDP 1.0, and the JAR is under 30 KiB; the result goes to `build-check.txt` |
| unit (`U`) | JVM | `tests/unit/UnitTest.java`, plain Java SE: text filters, wrapping, labels, the Claude Code lens, JSON bodies, encodings, URL and address grammar, the colour names, the starters of a flags column |
| security (`S`) | emulator | first in the order: a revoked token, the token in headers only and never on screen, read-only panes, a hostile hub (1 MiB answers, bad UTF-8, control characters, forged titles, a lying charset or program, forged inbox choices), an answer refused for a read-only token, the paths the app requests against the relay's list, and last a search of every log for the tokens and keys of the run |
| features (`F`, `J`) | emulator | list, open, reply, keys, auto refresh, outages, the keypad, lenses, per-pane views, the Text setting, pane names, the install file, the kind marks, the inbox and answers, brief answers, the list in the listing's order with its directories' colours, the quiet mark of a turn that ended, where a new pane starts |

Each emulator test starts its own hub, agent and tmux server on loopback
with throwaway tokens, and a relay (`tests/e2e/harness.py`) that records
every request and can misbehave on purpose: forge titles, lie about the
charset or the mode, answer with a megabyte. The phone is the real JAR in
the microemulator with `Muxway-Trace: 1` in its JAD, so the test reads what
the app puts on screen from the emulator's standard output. The emulator
switches screens on a thread of its own, and shows an alert at once but
every other screen in its turn, so the 2.0 build shows an alert through
`callSerially`, after the screen changes asked for before it, and traces it
once it is on screen and again once it has gone: a test dismisses an alert
no earlier than it is there, and moves on no earlier than the screen behind
it is back. The 1.0 JAR has no room for that; its tests give the screen a
moment instead.

```mermaid
flowchart LR
    E[scripts/e2e.sh] --> B[scripts/build.sh: both JARs, check-midp1.sh]
    B --> G[go build the hub from MUXWAY_CORE]
    G --> R[tests/e2e/run.py]
    R --> U[unit tests on the JVM]
    R --> X[Xvfb display]
    X --> M[microemulator: muxway1.jar, then muxway.jar]
    M --> D[xdotool clicks and keys, ImageMagick screenshots]
    D --> O[results.xml, summary.md, report/index.html]
```

The run directory holds `logs/<test>/` with `hub.log`, `agent.log`,
`relay.log` and `emulator-<build>.log` per test, `screens/<test>/<build>/`
with a screenshot per step (a run on another screen is `<build>@<device>`,
so the two do not land on each other), `build-check.txt`, `environment.txt`, and the
log search as the last test (`S99`) in `results.xml`.

### The suite's contract

Each repository provides `scripts/e2e.sh`. It builds the throwaway test
environment, runs the suite, writes one run directory under `test-runs/`
with at least `summary.md` and `results.xml` (JUnit), and exits non-zero if
any test failed.

Considered and not used: an Allure report on GitHub Pages (may be added
for trends), and committing runs to
the repository (logs and screenshots would risk leaking private data into
permanent history).
