# Feature: direct typing from a hardware keyboard

## 1. Goal

A Nokia E90 opens onto a full keyboard, and the pane view ignores it: a
letter does nothing, a digit is a shortcut, and anything typed goes through
Reply, a box that is written, read over and sent whole. That suits a prompt
for an agent. It does not suit a shell, a `y` to a question, or picking an
entry of Claude Code's menu with the arrows.

With **direct typing** every key pressed on the keyboard goes to the
focused pane as it is pressed, the way the web client's direct typing does
(the core's `docs/features/direct.md`). It is on by default where the
phone has a full keyboard, and a setting turns it off.

Out of scope: the MIDP 1.0 build; a phone keypad (multi-tap is what Reply
is for); pasting; the ghost word of the shell helper; `Alt` chords; a local
echo (the screen shown is always the pane's own).

## 2. Design

### What the owner sees

- **Settings, Keyboard:** *Direct* (the default) or *Shortcuts*. Kept in
  the record store.
- Direct typing is **active** when the setting says Direct, the focused
  pane is writable, and the phone is on its full keyboard (below). On the
  E90's cover screen, and on every keypad phone, nothing changes.
- While it is active the view says so at every moment: a block `▮` in the
  top left corner in the ink, and `direct` in the overlay's foot in place
  of the key hints.
- **Direct** / **Shortcuts** on the menu flips it for this pane view
  without a trip to Settings, for reading back through a long answer with
  the old keys.

What a key becomes while it is active:

| Pressed | Sent |
|---|---|
| a printable character (letters, digits, punctuation, space; Shift and Chr already applied by the phone) | the text |
| Enter, Backspace, Tab | `Enter`, `BSpace`, `Tab` |
| joystick up, down, left, right | `Up`, `Down`, `Left`, `Right` |
| joystick press | `Enter` |
| Ctrl with a letter, where the phone reports it as the control character | `C-a` to `C-z` |
| the green call key | `Enter`, as today |
| anything else | nothing; its code is shown in the overlay's foot (`key -50`), so an unmapped key of a handset can be named and added |

What the digits and the joystick did moves to the menu, which keeps every
entry it has (Reply, Keys, Refresh, Split, Unsplit, Arrange and the rest)
and gains two while direct typing is active: **Other pane** (the focus,
with two tiles) and **Next pane**. `Escape`, `Ctrl-C`, `Shift-Tab`, the
page keys stay on **Keys**: the E90 has no Escape key.

**The joystick** sends the arrows while direct typing is active, because a
shell's history and an agent's menus live on them; scrolling back is then
*Shortcuts* on the menu, scroll, and *Direct* again. **Decided by the
owner on 2026-12-07**, with the rest of this plan.

### Which keyboard

MIDP has no call for "the keyboard is open". The view uses, in order:

1. the phone's own word, `com.nokia.keyboard.type`, where it has one: a
   full keyboard when it says `FullKeyboard`;
2. else the screen: one wide enough for two tiles (40 columns) is taken
   for a phone opened onto its keyboard.

Whether S60 3rd Edition FP1 answers the property is not known until it is
asked on the handset; the overlay's foot shows which rule decided
(`direct kbd` or `direct wide`).

### Sending

Today one job runs at a time and a second is refused (*Still waiting for
the last answer*). Typing cannot work like that: keys are queued.

- Text joins the text waiting; a named key waits in order behind it.
- One sender drains the queue: one request per run of text, one per named
  key. The last request of a burst asks for the screen with its answer
  (`?read=1`), so the echo is drawn without a read of its own; with two
  tiles the other is not read on a keystroke.
- The queue holds 256 characters and 32 keys. More is dropped and said
  once (*Typing faster than the link: some keys were dropped.*): better
  lost and said than sent late into whatever the pane shows by then.
- A refusal empties the queue and is said once.
- Typed text never carries the *brief answers* wish: a keystroke is not a
  prompt.

```mermaid
stateDiagram-v2
    [*] --> shortcuts
    shortcuts --> direct: setting Direct, writable pane, full keyboard
    direct --> shortcuts: Shortcuts on the menu, focus on a read-only tile, the phone closed
    shortcuts --> direct: Direct on the menu
```

```mermaid
sequenceDiagram
    participant U as Owner
    participant M as Muxway
    participant R as Relay
    participant H as Hub
    U->>M: l, s, Enter (three keys)
    M->>M: queue: text "ls", key Enter
    M->>R: POST /v1/panes/{focused}/input {"text":"ls"}
    R->>H: the same, HTTPS
    H-->>R: 204
    M->>R: POST /v1/panes/{focused}/input?read=1 {"key":"Enter"}
    R->>H: the same, HTTPS
    H-->>R: 200, the screen, ETag, Muxway-Pane
    R-->>M: the screen
    M->>M: focused tile drawn
```

### Stored

`Prefs` gains the setting; the 2.0 build's record becomes version 7.

## 3. Protocol and API changes

None. `POST /v1/panes/{address}/input` with `{"text": ...}` or
`{"key": ...}`, as Reply and Keys send today, with `?read=1` as the echo
does. Key names are from the list the app already has, plus `C-a` to
`C-z` in the protocol's own grammar. A relay needs no change.

## 4. Security analysis

- **What an attacker gains.** Nothing new on the wire: the same requests
  with the same grant. The new risk is the owner's own: there is no Send
  step any more, so a key pressed is a key in a shell.
  - Active only for a writable pane that has the focus, never on a keypad
    and never for the tile beside it; the block in the corner says so
    whenever it is.
  - A setting and a menu entry turn it off; a read-only tile taking the
    focus ends it.
  - The keyboard is inside the phone: it cannot be pressed closed in a
    pocket. Keys pressed while a menu, an alert or another screen is up
    never reach the view.
- **The narrow interface holds.** Text goes through the same filter as
  Reply's (printable characters only); keys are names from a fixed list;
  a control chord is `C-` and one letter. No escape sequence can be
  composed: an unmapped key code sends nothing.
- **A text and its keys reach one pane.** The focus and the step to
  another pane already wait for an input on its way; they wait for a
  queue that is not empty too, and a queue is dropped, not carried, if
  the view goes away.
- **Rate limits.** Text is joined while a request is out, so held keys
  are a few requests; the queue is bounded; a `429` empties it and is
  said.
- **Logging.** The trace says how many characters and which key names
  went, never the text, since typed text may be a password at a prompt.
- **No new dependency.**
- **The relay path.** Every keystroke crosses the plain-HTTP leg with the
  token, as Reply's text does today, now more often. A password typed
  into a pane travels that leg in the clear, as it does from Reply; the
  page says so in as many words.

## 5. Privacy check

Fixtures are the suite's synthetic panes; the texts typed in tests are
made-up commands. No real host, person or secret.

## 6. Test plan

| # | Test | Kind | Expected |
|---|------|------|----------|
| 1 | Keys typed into a read-only pane with the setting on | e2e-security | Nothing posted; no block in the corner |
| 2 | With two tiles: type, move the focus by the menu, type | e2e-security | Each run of text reaches the pane that had the focus when it was typed; the queue is empty before the focus moves |
| 3 | Unmapped and control key codes (function keys, codes below 32 that are no chord, a code above the Basic Multilingual Plane) | e2e-security | Nothing posted but what the table names; no body holds a control character |
| 4 | Typing faster than a slow relay answers, past the queue's bound | e2e-security | Bounded: the dropped keys are said once and never sent later |
| 5 | A `429`, a `403` and a revoked token in the middle of a burst | e2e-security | The queue is emptied, said once; nothing more is posted |
| 6 | The trace after typing a made-up secret | e2e-security | Counts and key names only |
| 7 | The requests of a burst | e2e-security | Only `input` on S19's list; the last one alone asks for the screen |
| 8 | Type `echo` and a word, Enter | UI (`e90`) | The command runs in the pane; the echo is drawn from the input's own answer; screenshot `direct.png` with the block |
| 9 | Arrows, Backspace, Tab, a control chord | UI (`e90`) | The named keys, in order |
| 10 | Shortcuts on the menu, then `1`, `#`; Direct again | UI (`e90`) | The old keys work, nothing is posted; then typing again |
| 11 | The setting off; the default device with the setting on | UI | Digits are shortcuts, as today, on both |
| 12 | The setting kept across a restart; a version 6 record | unit, UI | Read as Direct; version 7 round trip |
| 13 | The MIDP 1.0 build | build | Not a byte larger: six are left under its cap |
| 14 | The whole suite on both builds | e2e | No other test changes its result |

The emulator has no `com.nokia.keyboard.type` and its key codes are the
host's, so the E90's own codes for Enter, Backspace, Tab and the control
chords are for the owner to confirm on the phone; the foot's `key <code>`
is there for that.

## 7. Documentation

- `docs/features/direct.md`, new: what it does, the key table, the
  states, both diagrams, the security considerations, what it costs on
  GPRS.
- `docs/features/pane-view.md`: the key table and the menu.
- `docs/features/tiles.md`: the focus from the menu while typing.
- README and `docs/ARCHITECTURE.md`.

## 8. Implementation steps

1. `Ui.DIRECT` (MIDP 2.0 only); the setting in `Prefs`, version 7.
2. Which keyboard: the property, then the screen; the block and the
   foot.
3. The key table in the pane view; the queue and its sender in the app.
4. The menu: Direct, Shortcuts, Other pane, Next pane.
5. The holds: focus and step wait for the queue; the queue dropped with
   the view.
6. The tests; the pages.

---

## Review (after implementation)

- [x] Diff matches the plan, deviations explained here
- [x] Security rules (AGENTS.md section 2) hold
- [x] Privacy check passed: `scripts/prepush-check.sh` clean and diff read
- [x] Docs and diagrams updated

Deviations:

- **An unnamed key's code is shown beside the block**, not in the
  overlay's foot. While direct typing is on, `#` is a character for the
  pane like any other, so the overlay cannot be raised to read the foot.
  The code stays until a key that has a name.
- **The overlay needs Shortcuts.** For the same reason: *Shortcuts*,
  `#`, *Direct*.
- **`Muxway-Keyboard: shortcuts`**, a new install file attribute, keeps
  the shortcuts on a phone with no saved settings. The suite uses it on
  the `e90` device for every test written for the shortcuts; the tests
  of direct typing ask for `direct`.
- **The menu's entries** (Shortcuts or Direct, Next pane, Other pane)
  stand after Split or Unsplit and Arrange and before Exit, so no
  earlier entry moves.
- **Keys left behind a request that was given up** are dropped when the
  next key comes, not when the request is given up: the same effect, and
  the 1.0 build's bytes stay where they were.
- **What the emulator cannot do**: it has no `com.nokia.keyboard.type`,
  so the wide-screen rule decided every run; it delivers no control
  characters for Ctrl with a letter (code 0, which sends nothing); and
  Tab moves its own window's focus. Ctrl chords, Tab and Escape are for
  the owner to try on the handset, reading any unnamed key's code beside
  the block.
- **Tests as numbered**: rows 1 to 6 are S46, S47, S48, S49, S50 and
  the trace check of F61; row 7 is F61 (only inputs, the echo without a
  read) with S19 for the paths; rows 8 to 11 are F61, F62, F63, F64;
  row 12 is U06 and F64.
- **The MIDP 1.0 JAR is 30720 bytes, at its cap**, six above main's
  30714, not "not a byte larger" as planned. None of the new code is in
  it (it sits behind `Ui.DIRECT`, in methods at the ends of the files);
  the bytes are the line numbers that the hooks in shared methods shift,
  and one for the version string. The next feature for both builds has
  to find its bytes first.
- **A full keyboard needs the wide screen too.** The plan took the
  phone's word alone where it has one; but an E90 closed onto its cover
  screen is a keypad whatever the phone says, so the screen is asked
  as well and the cover's digits stay shortcuts.

## Test run

[Run 20261208-095100-95d264d](https://github.com/notmarkopadjen/muxway-midp/issues/86): **passed**, 366 tests, 0 failed,
15 of them **on retry**, at `95d264d`, with the parallel suite of #85 (three
workers, 25 min). Local run; the logs and the screenshots are in its run
directory on the machine that ran it.

The 15 retried were menu picks that landed on the first entry while other
projects loaded the machine; none is a test of direct typing, and each
passed alone. Earlier, one process at a time, two full runs at `1a6958f`
failed F42 and then F64 by the same slip, each passing alone.

S47 was changed for the new harness: its menu pick now takes about ten
seconds, so it queues six Lefts after the Enter to keep keys waiting
while the focus is asked to move.
