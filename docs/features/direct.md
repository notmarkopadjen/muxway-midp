# Direct typing: a full keyboard types into the pane

The MIDP 2.0 build, on a phone that opens onto a full keyboard (the Nokia
E90 and its kind).

Reply composes: a line is written in a box, read over and sent whole,
which suits a prompt for an AI agent. It does not suit a shell, a `y` to
a question, or Claude Code's menus, which want keys as they come. With
**direct typing** every key pressed on the keyboard goes to the focused
pane as it is pressed, as the web client's direct typing does (the
core's `docs/features/direct.md`), within what a phone's keys can say.

## Using it

It is **on by default** and active when three things hold:

- **Settings, Keyboard** says *Direct* (the default; *Shortcuts* turns it
  off and is kept across restarts);
- the focused pane is **writable**;
- the phone is on a **full keyboard**: its screen is wide enough for
  [two tiles](tiles.md) (40 columns), which on an E90 is the phone
  opened, and where the phone has a word for its keyboard
  (`com.nokia.keyboard.type`) the word is `FullKeyboard`. The screen is
  asked even then: closed onto its cover screen the E90 is a keypad.

While it is active a **block `▮` in the top left corner** says so,
and the overlay's foot says `direct kbd` (the phone said so too) or
`direct wide` (the screen alone) in place of the key hints. On the
E90's cover screen and on every keypad phone nothing changes: the digits
are the shortcuts of the [pane view](pane-view.md#keypad).

| Pressed | Sent |
|---|---|
| a printable character: letters, digits, punctuation, space, `#` and `*` (Shift and Chr already applied by the phone) | the text |
| Enter, the green call key | `Enter` |
| Backspace (code 8, or the Nokia clear key, -8) | `BSpace` |
| Tab | `Tab` |
| Escape, where the phone has one | `Escape` |
| Ctrl with a letter, where the phone reports it as the control character (codes 1 to 26) | `C-a` to `C-z` |
| joystick up, down, left, right | `Up`, `Down`, `Left`, `Right` |
| joystick press | `Enter` |
| any other key | nothing; its code is shown beside the block (`key -50`) until a key with a name, so a handset's own code can be read off the screen and added |

`Escape`, `Ctrl-C`, `Shift-Tab` and the page keys stay on **Keys**: the
E90 has no Escape key.

What the digits and the joystick did moves to the menu, which keeps every
entry it had and gains, while direct typing is active:

| Entry | Does |
|---|---|
| **Shortcuts** | the keys are the view's again, for this pane view; the setting is not touched. Then **Direct** takes them back |
| **Next pane** | the next pane of the list, as joystick right did |
| **Other pane** | with two tiles: the focus to the other one, as `4` / `6` did |

To scroll back through a long answer: **Shortcuts**, scroll with the
joystick or `2` / `8`, **Direct**.

An install file may ask for the shortcuts on a phone that has no
settings yet: `Muxway-Keyboard: shortcuts` (see [install](install.md)).

## How it works

```mermaid
stateDiagram-v2
    [*] --> shortcuts
    shortcuts --> direct: setting Direct, writable pane, full keyboard
    direct --> shortcuts: Shortcuts on the menu, the focus on a read-only tile, the phone closed
    shortcuts --> direct: Direct on the menu
```

Keys are queued, not refused while a request is out. Text joins the text
waiting; a named key waits behind it in order. Each time a request ends
the next item goes: one request per run of text, one per named key. The
last request of a burst asks for the screen with its answer (`?read=1`),
so the echo is drawn without a read of its own; with two tiles the other
is not read on a keystroke.

```mermaid
sequenceDiagram
    participant U as Owner
    participant M as Muxway
    participant R as Relay
    participant H as Hub
    U->>M: l, s, Enter
    M->>M: queue: text "ls", key Enter
    M->>R: POST /v1/panes/{focused}/input {"text":"ls"}
    R->>H: the same, HTTPS
    H-->>R: 204
    M->>R: POST /v1/panes/{focused}/input?read=1 {"key":"Enter"}
    R->>H: the same, HTTPS
    H-->>R: 200, the screen, ETag, Muxway-Pane
    R-->>M: the screen
    M->>M: the focused tile drawn
```

- The queue holds 256 characters in a run of text and 32 runs and keys.
  More is dropped and said once (*Typing faster than the link: some keys
  were dropped.*): a key sent late lands in whatever the pane shows by
  then.
- A refusal (`403`, `429`, any error) or a lost connection empties the
  queue; the problem is said once, as Reply's is. Keys left behind a
  request that was given up (*No answer from the server.*) are dropped
  when the next key comes, never sent after it.
- Opening another pane, or Shortcuts, empties the queue.
- Typed text never carries the [brief answers](brief-answers.md) wish: a
  keystroke is not a prompt.

No protocol change: the same `POST /v1/panes/{address}/input` with
`{"text": ...}` or `{"key": ...}` that Reply and Keys send. A relay
needs nothing new.

## Security considerations

- **No Send step.** A key pressed is a key in a shell. Direct typing is
  active only for the writable pane that has the focus, never on a
  keypad and never for the tile beside it; the block in the corner shows
  whenever it is. The keyboard is inside the phone, so it is not pressed
  in a pocket; keys pressed while a menu, an alert or another screen is
  up never reach the view.
- **The narrow interface holds.** Text goes through the same filter as
  Reply's (printable characters only); keys are names from a fixed list;
  a control chord is `C-` and one letter. A key with no name sends
  nothing, so no escape sequence can be composed.
- **One pane per key.** Moving the focus and stepping to another pane
  wait while keys are queued, as they wait for Reply's text and its
  Enter.
- **Rate limits.** Text typed while a request is out is joined, so held
  keys make few requests; the queue is bounded; a `429` empties it.
- **Nothing typed is logged.** The trace says how many characters and
  which key names went, never the text: what is typed at a prompt may be
  a password.
- **The relay path.** Every keystroke crosses the plain-HTTP leg between
  the phone and its [relay](relay.md) with the token, as Reply's text
  does, only more often. **A password typed into a pane crosses that leg
  in the clear.** On GPRS each run of keys is also a request on the
  operator's meter.

## Tests

F61 to F64 (typing a command, editing keys and the joystick, the menu's
Shortcuts and Direct, the setting and a keypad phone) and S46 to S50 (a
read-only pane, two tiles, keys with no name, a full queue, a refusal in
the middle of a burst), on the `e90` device; see `docs/testing.md`. The
emulator has no `com.nokia.keyboard.type`, delivers no control
characters, and keeps Tab for its own window, so the E90's own codes
for those are to be read off the handset (the code beside the block).
