# Feature: brief answers, projects and their colour, the quiet check, where a pane starts

> One plan for one round: issues #70, #71, #72 and #73, each parity with
> a part of the core that is merged and published in the protocol. The
> owner's decisions are in the issues (2026-12-05) and are quoted here
> where they settle a design.

## 1. Goal

Four things the other clients do and the keypad phone does not yet:

- **Brief answers (#70).** A text sent from the phone to a pane that
  runs an AI CLI carries `"brief": true`, so the answer comes in two or
  three sentences where that is enough. A setting, on by default.
- **Projects (#71).** Inside a host the list keeps the panes of one
  directory together, and a pane carries its directory's colour, which
  the hub names in the text listing's last column, the owner's pin
  already applied.
- **The quiet check (#72).** A pane whose AI CLI ended its turn, and
  which no longer waits, keeps a quiet mark in the list.
- **Where a pane starts (#73).** `+ pane` asks where the new pane
  starts (here, another of the host's directories, home) and, where the
  host lists installed AI CLIs, what it begins with.

Out of scope: pinning a colour from the phone (decided: no pick here),
remembering last picks in the record store (decided), the done mark in
the overlay (decided: the list only), any change to the core, and
anything on a relay or gateway of the owner's.

**The MIDP 1.0 build.** Its JAR is 30675 bytes under a cap of 30720: 45
bytes are free. Every part is built behind a constant of `Ui`, as the
parts before it were, and is turned on in the 1.0 build only if the JAR
stays under the cap with nothing else taken out. #71 and #73 were
decided with that in mind (*the letter only where the bytes allow*,
*the 2.0 build only*). #70 asks for both builds and #72 does not say;
the plan measures both and the review below says what the bytes
allowed. Nothing an earlier feature gave the 1.0 build is removed to
make room without the owner's word.

## 2. Design

### 2.1 What is read

Two calls the phone already makes, more of their columns read:

- `GET /v1/hosts`, third column: the words `brief`, `cwd`, `home`, and
  the last word `start=claude,codex` (`start=` alone: none installed).
- `GET /v1/panes`: column 9 `cwd` (read today for the folder), column
  12 `done_at`, column 13 `colour`.

Per row of the list the 2.0 build keeps three more values beside the
ones it has: the directory, the colour's index, and whether an AI CLI
is named there (`Text.harness`, the names the list already gives).

### 2.2 Brief answers (#70)

`Prefs.brief`, true by default, in the record store (record version 5
on the 2.0 build; an older record reads as on). In Settings a
`ChoiceGroup` of one box, *Brief answers*, shown only while some host
of the last list read names `brief`: before any list there is nothing
to offer and the default stands.

A `text` (Send, Type, a pick of the Commands list, which is a text)
carries `,"brief":true` when the setting is on, the pane's host lists
`brief`, and the pane runs an AI CLI as the list names it. The Reply
box holds 500 characters, so a prompt is always one request and the
whole of it carries the flag; the Enter after it is a key and never
does. Nothing is added to the text and nothing on the screen changes.
Mail, answers and keys are not texts typed into a pane and carry
nothing.

```mermaid
sequenceDiagram
    participant P as Phone
    participant R as Relay
    participant H as Hub
    participant A as Host agent
    P->>R: GET /v1/hosts
    R-->>P: alice-laptop TAB online TAB ...|brief|...
    Note over P: Settings offers Brief answers (on)
    P->>R: POST /v1/panes/alice-laptop/work/0.0/input {"text":"why did the build fail","brief":true}
    R->>H: the same
    H->>A: input, brief
    A-->>H: typed; the CLI's prompt hook adds the agent's own sentence
    H-->>R: 204
    P->>R: POST .../input?read=1 {"key":"Enter"}
    Note over P,R: a key never carries brief
```

### 2.3 Projects and the colour (#71)

The hub says the colour by name; the phone does not work it out (the
directory column is rewritten for the phone's charset, the formula
runs over the path's own bytes). `Text.hue(name)` gives the entry's
index, 0 to 11 by the table's order, and -1 for `none`, an empty
column, and anything that is not one of the twelve names.

**Order.** Inside a host the panes of one directory stand together:
listing order, each directory's panes pulled up behind its first, the
panes without a directory last. A row counts as having a directory
only when the hub wrote the colour column, so a hub before
2026-12-05 gives the list as it is today. A talk group still keeps its
rows together behind its edge (the frame needs adjacent rows), applied
after the project order; where the two disagree the talk group wins
for the ten minutes it lasts, and the colour ties a pulled row back to
its project. No heading: the host line stays the only one (decided).

```mermaid
flowchart LR
    L["a host's rows, listing order"] --> D["one directory's rows together,<br/>behind the directory's first row"]
    D --> N["rows without a directory last"]
    N --> T["a talk group's rows together,<br/>behind its first row, edge column"]
    T --> S["the list: hue bar, edge, write mark, kind mark, name"]
```

**The mark.** The list is the phone's own `List`, whose text has one
colour, so the hue is the row's image: a bar three pixels wide in the
entry's colour, as high as the phone's default font, a transparent bar
of the same size on a row without a colour while any row has one (so
the names stay in a column). The phone's ground decides the set:
`Display.getColor(COLOR_BACKGROUND)` darker than mid grey takes the
dark themes' hues, lighter the paper ones. In the pane view's overlay
the same bar leads the top row, on a cell of the theme's ground, in the
set of the theme chosen. The trace says the colours by name (`Hues:`,
one per pane row, `-` for none; the overlay's `Info on` line ends
`hue <name>`), which is what the tests read; no path is traced beyond
the folder the row shows today.

### 2.4 The quiet check (#72)

A row whose command names an AI CLI, whose `kind` is empty and whose
`done_at` column is one to twelve digits shows the quiet mark where a
waiting pane has its kind's character. Anything else in the column is
taken as empty. A waiting pane keeps its mark (`v` for `done`), a
parked one `zz`. The hub clears `done_at` when the CLI works again, so
*neither waits nor works* is the column and the empty kind together.

The issue recommends *the same mark drawn plain where the waiting one
is drawn lit*. A `List` row has no plain and lit: both would be the
same `v` and the list could not say which pane still calls. So the
quiet mark is a character of its own, smaller than the check: `.`
(`*.Claude /app`, beside `*vClaude /muxway` for one that waits). This
is the one place the plan departs from the issue's wording; it is an
open question for the owner in the pull request. The overlay does not
show it (decided: the list only), no inbox entry, no alert.

```mermaid
stateDiagram-v2
    [*] --> quiet
    quiet --> waiting: kind in the listing (v ? ! z)
    waiting --> done: the notice was seen, done_at stays
    done --> quiet: the CLI works again, done_at goes
    waiting --> quiet: working event
    note right of done: an AI CLI's row shows "." (MIDP 2.0)
```

### 2.5 Where a pane starts (#73)

On the 2.0 build, between `+ pane` and the confirmation:

1. **Where**, a `List`: *Here* (with the split pane's folder when the
   phone was told it), then at most seven other directories of that
   host, each once, in listing order, then *Home*. The directories are
   the ones the list holds for that host's panes (the hub tells a
   directory to a writer only), each with its hue bar. Offered on a
   host that lists `cwd` (directories) or `home` (*Home*); a host with
   neither, or with `cwd` and no other directory and no `home`, has
   nothing to ask and this step is skipped.
2. **What**, a second `List`, only where the host's `start=` names
   CLIs: *Shell*, then the installed ones by their names (Claude,
   Codex, Antigravity, Gemini, Copilot, OpenCode), in the host's order.
   Words that are not of the fixed list of six are dropped on reading.
3. The confirmation as today (*Beside*, *Below*, *Cancel*), its
   question saying what was picked.

The body is `{"direction":"h"}` plus `"dir":"<path>"` or `"home":true`
(never both: one pick) plus `"start":"<word>"`. *Here* and *Shell* send
nothing, so a host with nothing to ask, and an older hub, get the body
they get today. A `400` says *The host refused it. Nothing was made.*
and the list stays. Nothing is remembered between two `+ pane`s.

A directory is offered only if it passes the shape the hub asks of
`dir`: absolute, no empty, `.` or `..` segment, no trailing slash, at
most 1024 bytes as UTF-8. On the Latin-1 and ASCII settings the hub
has rewritten the path for the charset; the row shows exactly the text
that is sent, and the host resolves it under its preview roots or
refuses it.

```mermaid
stateDiagram-v2
    [*] --> Panes
    Panes --> Where: + pane, the host lists cwd with another directory, or home
    Panes --> What: + pane, nothing to ask about where, the host names starters
    Panes --> Confirm: + pane, nothing to ask
    Where --> What: a pick, the host names starters
    Where --> Confirm: a pick, no starters
    What --> Confirm: Shell or a CLI
    Where --> Panes: Back
    What --> Panes: Back
    Confirm --> Pane: Beside or Below, 201, the new pane opened
    Confirm --> Panes: Cancel, or a refusal said in words
```

## 3. Protocol and API changes

None to the protocol: this client reads and sends what
`docs/protocol/v1.md` of the core already specifies.

| Call | What is new here |
|---|---|
| `GET /v1/hosts` (text) | the words `brief`, `cwd`, `home`, `start=...` of the third column are read |
| `GET /v1/panes` (text) | columns 12 (`done_at`) and 13 (`colour`) are read |
| `POST /v1/panes/{address}/input` | `{"text":"...","brief":true}` under the rule of 2.2 |
| `POST /v1/windows/{host}/{session}/{window}/panes` | `{"direction":"v","dir":"/home/alice/src/app","start":"claude"}`, `{"direction":"h","home":true}` |

No new path: a relay that lists paths forwards what it forwards today.
A relay that lists the *fields* it lets through must add `brief`,
`dir`, `home` and `start`; the relay page says so.

## 4. Security analysis

- **What abuse gains.** `brief` is a wish: the text is typed as without
  it and no word of the client's reaches the agent's sentence. `dir`,
  `home` and `start` choose where a shell the token could already make
  starts, and one of six fixed words the host's agent types itself. All
  three need the write grant the split needed before, and the host's
  own flags; the hub and the agent check everything again.
- **Authorisation.** Unchanged: the token's write grant on the pane
  (input) or covering the new pane (split). A read-only token has no
  `+ pane`, sends no text, is told no directory and so sees no colour
  and no group.
- **Input across the boundary.** Everything new comes through the relay
  and is treated as hostile: a colour is matched against twelve names
  and nothing else is drawn; `done_at` must be digits; a flag is a word
  matched exactly; a starter must be one of six words; a directory must
  pass the shape of 2.5 and is sent as a JSON string with `"` and `\`
  escaped, control characters already dropped by the answer filter. A
  relay that invents `brief`, `cwd`, `home` or a starter makes the
  phone offer or send a field the hub refuses with `400`; that is said
  in words and nothing is typed or made. A pick is never typed text.
- **Never dir with home**, never `brief` with a key: by construction,
  each body is built in one place and unit-tested.
- **Still confirmed.** The split is behind the same confirm list.
- **The plain-HTTP path (MIDP 1.0, WAP).** Whatever the 1.0 build
  sends of this is one more boolean in a body that already travels in
  the clear to the relay; nothing secret is added. The directory names
  in the listing travel that path today.
- **Logged.** The phone logs nothing. The trace (test builds) gains
  colour names and the picks' labels, which are the folder names the
  row shows today; no token, no pane content.
- **Dependencies.** None new.

## 5. Privacy check

Fixtures are synthetic: `alice-laptop`, directories made under the
run's throwaway root (`project`, `other`), stand-in scripts named
after the CLIs that print one fixed line. The test agent runs with a
`HOME` and a `PATH` of the run's own, so no CLI installed on the
machine that runs the suite, and no home directory of a real user,
reaches a listing, a log or a screenshot. Docs use `alice`,
`/home/alice/src/...`.

## 6. Test plan

| # | Test | Kind | Expected |
|---|------|------|----------|
| S36 | Brief goes only where it may: not to a shell pane, not to a host without the flag, never with a key, not with the setting off; a relay that claims the flag for an old hub | e2e-security | the bodies at the relay; the hub's `400` said in words and nothing typed |
| S37 | A relay that forges the colour and done columns: names that are no colour, 300 letters, control characters, a time of letters | e2e-security | no mark, no bar, rows printable and cut, the list in the hub's order |
| S38 | A reader's list is unchanged: no group, no colour, no `+ pane` | e2e-security | the list as the hub orders it, `Hues:` all `-` |
| S39 | A relay that claims `cwd`, `home` and a starter the host has not got: the pick is sent, the hub's `400` is said, nothing is made; a host without the flags is sent none of the fields | e2e-security | bodies at the relay; the pane count |
| U | `Text.hue` (twelve names, `none`, junk), `Text.doneAt`, `Text.dir`, the starters of a flags column (empty, one, several, junk), the project order, the two bodies (brief only with a text; dir and home never together) | unit | as written |
| F54 | Brief answers: on by default, the text carries the flag and Enter does not; off in Settings and kept across a restart | e2e-ui (`settings`, `sent`) | bodies at the relay; the pane got the text |
| F55 | Two panes of one directory adjacent inside their host, another directory's after, a pane without a directory last and unmarked; the colour named for each; the overlay's hue | e2e-ui (`projects`, `overlay`) | the order and `Hues:` |
| F56 | A turn that ended: the waiting `v`, then the quiet mark once the notice is seen; nothing in the inbox; a shell pane with the column unmarked; a hub without the column as today | e2e-ui (`waiting`, `quiet`) | the rows |
| F57 | `+ pane` asks where and what: another directory with Claude, Home with Shell, Here; each body, the new pane where it was asked | e2e-ui (`where`, `what`, `confirm`) | bodies at the relay, the panes' directories |
| all | the whole suite on both builds | all | green; the 1.0 JAR under 30720 bytes |

On the 1.0 build each test checks what that build does: where a part
is 2.0 only, that the list and the bodies are as today.

Not run here, and said so in the pull request: a real handset (how the
bar looks in a phone's own `List`, and whether its font has room for
it), and a hub older than 2026-12-05 (stood in for by the relay
cutting the columns).

## 7. Documentation

- `docs/features/brief-answers.md`, new: the setting, the rule, the
  sequence diagram, security.
- `docs/features/pane-view.md`: the list's order by project, the hue
  bar, the quiet check in the states table and its diagram, the
  overlay's bar.
- `docs/features/new-panes.md`: the two lists, the bodies, the state
  diagram, security.
- `docs/features/relay.md`: the four fields.
- `docs/ARCHITECTURE.md`, `docs/testing.md`, `README.md`: where they
  list columns, flags, tests or features.

## 8. Implementation steps

1. This plan.
2. The harness: the test agent's own `HOME` and `PATH`, stand-in CLIs.
3. Brief answers: `Prefs`, Settings, the body, unit tests, S36, F54,
   the page.
4. Projects and the colour: the columns, the order, the bar, the
   overlay, unit tests, S37, S38, F55, the page.
5. The quiet check: the column, the mark, unit tests, F56, the page.
6. Where a pane starts: the flags, the two lists, the body, unit
   tests, S39, F57, the page.
7. The 1.0 build measured for each part; the review says the outcome.
8. The whole suite, the review, the run recorded.

---

## Review (after implementation)

- [x] Diff matches the plan, deviations explained here
- [x] Security rules (AGENTS.md section 2) hold
- [x] Privacy check passed: `scripts/prepush-check.sh` clean and diff read
- [x] Docs and diagrams updated

**The MIDP 1.0 build has none of the four.** Measured, as section 1
said it would be:

| | bytes |
|---|---|
| the 1.0 JAR before this round | 30675 (45 under the cap of 30720) |
| with all four parts built behind `Ui` constants that are false there | 30703 (17 under) |
| the same with the AI CLIs named on a row and nothing else (`Text.ai` reached from the list) | 31150 (430 over) |

Brief answers (#70) and the quiet mark (#72) both go only to a pane
that runs an AI CLI *as the client names one*, and the names alone are
447 bytes; the hosts' flags, the setting and its record field (#70)
would come on top. The letter of a directory's colour (#71) needs the
twelve names to find the letter, more than the 17 bytes that are left.
#73 was decided for the 2.0 build only. So `Ui.BRIEF`, `Ui.PROJECTS`,
`Ui.DONE` and `Ui.WHERE` are false in the 1.0 build, its list, its
bodies and its menus are as they were, and the tests say so on that
build (S36, S37, S38, F54, F55, F56 run on both). Nothing an earlier
feature gave the small build was taken out to make room. The 28 bytes
the round did cost it are the shared code's: the tables were moved
into classes ProGuard drops there (`Theme`, `Commands`) after the first
build came out 409 over.

#70 asks for *both builds*, and the core's guideline says the 1.0
build shows the colour's letter: both are open with the owner, and
the pull request says so. Making room would mean dropping something
the small build has today.

**Deviations from the plan**

- **The setting is the off switch in the record** (`Prefs.noBrief`):
  a field that starts false costs the 1.0 JAR nothing, and a record
  from before the setting reads as on by construction.
- **A row with a colour and no directory** is drawn as the hub (or a
  relay) says: the colour column is taken on its own, and only the
  grouping needs the directory. The hub never writes that pair.
- **The quiet mark is `.`**, as section 2.4 argued, not the waiting
  `v` drawn another way: the phone's `List` has one way to draw a
  character. Open with the owner.
- **Test ids.** As planned, S36 to S39 and F54 to F57.
- **An existing test changed**: F43 (themes) pressed Down nine times to
  reach *Paper* from the top, one more than it takes, and was held by
  the end of the form; with the *Brief answers* box after the themes
  the ninth Down reached the box. The emulator enters a group at its
  chosen entry, so *Paper* is eight Downs away once *Green* is chosen,
  and the test now says so.
- **The harness** gives the test agent a `HOME`, a `PATH` and a UTF-8
  locale of the run's own. Before, the agent inherited the
  environment of whoever ran the suite: its `home` flag and the AI
  CLIs it listed were the machine's, which a `+ pane` test cannot
  have, and which would have put the names of the installed CLIs into
  a run's logs.
- **Commits** are fewer and larger than section 8 lists: the four
  parts share the list's loop, the parallel vectors and the two test
  files, and were built and tested together.

**What the local review found and fixed**: the tables of names in
`Text` were kept by the 1.0 build through its static initialiser
(moved); the quiet mark first cost the shared row code a local
(restructured so the 1.0 build compiles none of it); a comment on
`Text.dir` promised a check it does not make (the body escapes quotes
instead).

**Not run**: a real handset. How the bar looks in a phone's own
`List`, whether a phone's `Display.getColor` tells the truth about
its ground, and whether an old phone draws a row's image at all are
for a phone to say; the emulator draws the bar and answers white. A
hub older than 2026-12-05 was stood in for by the relay cutting the
listing at the pane's id (F56) and refusing the `brief` field (S36).

## Test run

**335 tests, 0 failed** — 89 `midp2`, 51 `midp1`, 9 `midp2@e90`, 185
unit cases and the log search, against the core at `7983a1b` (its
`main` of 2026-12-05). Run `20261205-231814-0a84f5f`, recorded as issue
[#75](https://github.com/notmarkopadjen/muxway-midp/issues/75). The
1.0 JAR is 30703 bytes, 17 under the cap; the 2.0 JAR 72496.

The run before it, on the commit before, had three failures, all in
the tests and none in the app: F20 on both builds (the test agent's
new environment had no locale, so its tmux wrote a title's spark as
an underscore) and F43 (the themes test's ninth Down, see the review).
Both are fixed in the commit the run above is of.

| Test | Builds | What it says |
|---|---|---|
| S36 | both | brief not to a shell, not without the host's flag, never with a key; a hub that refuses the field: said in words, nothing typed, no Enter after it |
| S37 | both | a colour in capitals, 300 letters, control characters and a time of letters draw nothing |
| S38 | both | a reader is told no directory and no colour, and its list is the hub's |
| S39 | 2.0 | a relay's `cwd`, `home` and starters: the hub's `400` said, no pane made; without the flags the plain body |
| F54 | both | on by default, off in Settings, kept off across a restart |
| F55 | both | the order by project, the hub's colours, a pin and a `none` from another client, the overlay |
| F56 | both | `v` while it waits, `.` once seen, nothing in the inbox, a shell unmarked, an older hub as before, gone when working |
| F57 | 2.0 | another directory with Claude, home with the shell, here; the stand-in CLI started in the directory asked for |
