# New panes and sessions, and closing a pane

Where a host's owner allowed it, a client can start a session and
split a window, and close a pane, as the core's
[new panes](https://github.com/notmarkopadjen/muxway/blob/main/docs/features/new-panes.md)
page says. The MIDP 2.0 build offers each where the hub's hosts
listing says the host allows it: in text mode the hosts call carries a
third column, the host's flags as words joined by `|` (`sessions`,
`close`, `mail`, `later`, `ask`, ...), proposed in the core's text-mode
parity issue; a hub without the column offers none of this.

## + session

**+ session** is on the pane list's menu while some host's agent runs
with `--allow-sessions`; it acts on the host of the row under the
cursor, a pane's row or the host's line (see [the pane
view](pane-view.md#the-list)), and says *This host does not start
sessions.* where that host's flags lack it. A box asks for the session's
name, `a-z`, `0-9`, `-` and `_`, up to 32, checked on the phone before
anything is asked; **Start** posts `{"name": "..."}` to
`POST /v1/hosts/{host}/sessions`. On `201` the list is read again and
the session's first pane opens. *That name exists.* and *Too many
sessions.* are the hub's `409`s, *This host does not start sessions.*
its `404`, *Read only.* a grant that does not cover the name.

## + pane

**+ pane** is on the pane list's menu while the list holds a writable
pane; on a writable row under the cursor it asks *New pane beside
<name>?* with **Beside**, **Below** and **Cancel** (the phone cannot see
the window's shape, so the owner picks the split), on a host line or a
read-only row *Pick a writable pane first.* The pick posts
`{"direction": "h"}` or `"v"` to
`POST /v1/windows/{host}/{session}/{window}/panes`, the path from the
pane's address; on `201` the list is read again and the new pane
opens. *The window is full.* is the hub's `409`.

### Where the pane starts, and what it begins with

Starting an AI CLI in a project is the likely reason to make a pane
from a phone, so before the confirmation `+ pane` asks, where the
host's flags say it takes an answer (the third column of `GET
/v1/hosts`: `cwd`, `home`, and last `start=claude,codex`, the AI CLIs
the host's agent found installed):

1. **New pane starts**, a list:
   - **Here**, with the folder of the pane under the cursor when the
     phone was told it. Nothing is sent for it: the host starts the
     pane where the pane it splits stands, as it always did (the
     window's active pane when the token may type into it, which need
     not be the row under the cursor).
   - the host's **other directories**, at most seven, each once, in the
     list's order, each behind the bar of its colour (see [the
     list](pane-view.md#the-directory-on-the-row-and-its-colour)), a long
     path cut to its end after two dots. They are the directories the
     list holds for that host's panes, which the hub tells a writer
     and nobody else; the phone has no directory listing and no box to
     type a path in. On a host that lists `cwd`.
   - **Home**, the home directory of the user the host's agent runs
     as: a word, never a path, and the phone is not told where it is.
     On a host that lists `home`.
2. **Begins with**, a second list, only where the host names starters:
   **Shell**, then the installed ones by name (Claude, Codex,
   Antigravity, Gemini, Copilot, OpenCode) in the host's order. A word
   after `start=` that is not one of the protocol's six is dropped.
3. The confirmation as before, its question saying what was picked:
   *New pane in ../src/other with Claude beside review?*

A host with nothing to ask (neither flag, or `cwd` with no other
directory and no `home`, and no starters) confirms at once, as before.
*Back* on either list returns to the panes and asks nothing of the
host. Nothing is remembered: every `+ pane` starts from *Here* and
*Shell*.

| Pick | Body |
|---|---|
| Here, Shell | `{"direction":"h"}` |
| a directory, Claude | `{"direction":"v","dir":"/home/alice/src/other","start":"claude"}` |
| Home, Shell | `{"direction":"h","home":true}` |
| Home, Codex | `{"direction":"h","home":true,"start":"codex"}` |

`dir` and `home` are one pick and never travel together. The host
resolves a `dir` under its preview roots and its agent types the
starter's word and Enter into the new pane itself; a directory the
roots do not cover, a host without a home, a CLI it has not got are
the hub's `400`: *The host refused it. Nothing was made.*

On the Latin-1 and ASCII Text settings the hub has rewritten the
directory column for the charset. The row shows exactly the text that
is sent; a path with a letter outside the charset is then not the
host's path, and the host refuses it or, where the rewritten path
exists under a root, starts the pane in the directory the row named.

## Close

**Close** on a writable pane's menu, on a host whose agent runs with
`--allow-close`, asks *Close the pane on <host>? What runs in it ends;
a session ends with its last pane.* with **Close** and **Keep**.
*Close* posts to `POST /v1/panes/{address}/close`; on `204` the phone
returns to the list and reads it again. *This host does not close
panes.* is the hub's `404`.

```mermaid
sequenceDiagram
    participant P as Phone (MIDP 2.0)
    participant R as Relay
    participant H as Hub
    P->>R: GET /v1/hosts
    R-->>P: alice-laptop TAB online TAB sessions|close|mail|later|ask
    Note over P: + session and + pane on the list's menu; Close on the pane's
    P->>R: POST /v1/hosts/alice-laptop/sessions {"name":"scratch"}
    R->>H: the same, Authorization: Bearer
    H-->>R: 201 {"pane": {"address": "alice-laptop/scratch/0.0", ...}}
    R-->>P: 201
    P->>R: GET /v1/hosts, GET /v1/panes
    Note over P: the new pane opened
    P->>R: POST /v1/windows/alice-laptop/scratch/0/panes {"direction":"v"}
    R-->>P: 201 {"pane": {"address": "alice-laptop/scratch/0.1", ...}}
    P->>R: POST /v1/panes/alice-laptop/scratch/0.1/close {}
    R-->>P: 204 (200 ok through a WAP relay)
    P->>R: GET /v1/hosts, GET /v1/panes
    Note over P: the list, without it
```

```mermaid
stateDiagram-v2
    [*] --> Panes
    Panes --> Session: + session on the menu, the host of the row under the cursor
    Session --> Pane: Start, 201, the list read again, the first pane opened
    Session --> Panes: Back, or a name refused on the phone
    Panes --> Where: + pane, the host lists cwd with another directory, or home
    Panes --> What: + pane, nothing to ask about where, the host names starters
    Panes --> Confirm: + pane on a writable row, nothing to ask
    Where --> What: a pick, the host names starters
    Where --> Confirm: a pick, no starters
    What --> Confirm: Shell or an AI CLI
    Where --> Panes: Back
    What --> Panes: Back
    Pane --> Confirm: Close
    Confirm --> Pane: Beside or Below, 201, the new pane opened
    Confirm --> Panes: Cancel, or a refusal in words; Close, 204, the list read again; Keep back to the pane
```

```mermaid
sequenceDiagram
    participant P as Phone (MIDP 2.0)
    participant R as Relay
    participant H as Hub
    participant A as Host agent
    P->>R: GET /v1/hosts
    R-->>P: alice-laptop TAB online TAB ...|cwd|home|...|start=claude,codex
    P->>R: GET /v1/panes
    R-->>P: rows, the ninth column each pane's directory
    Note over P: + pane: New pane starts (Here, /src/other, Home), Begins with (Shell, Claude, Codex), Beside or Below
    P->>R: POST /v1/windows/alice-laptop/work/0/panes {"direction":"v","dir":"/home/alice/src/other","start":"claude"}
    R->>H: the same
    H->>A: split, path, start
    Note over A: resolves the path under its preview roots, makes the pane, types "claude" and Enter itself
    A-->>H: the new pane
    H-->>R: 201 {"pane": {"address": "alice-laptop/work/0.2", ...}}
    R-->>P: 201
    Note over P: the list read again, the new pane opened
```

## The MIDP 1.0 build

None of this: the small build reads the hosts call for the offline
hosts only and ignores any further column (`Ui.HOSTS` is false there,
and `Ui.WHERE` with it).

## The relay

A relay forwards three more paths for this: `POST
/v1/hosts/{host}/sessions`, `POST
/v1/windows/{host}/{session}/{window}/panes` and `POST
/v1/panes/{address}/close`. See [running a relay](relay.md). A relay
that lists the fields it lets through adds `dir`, `home` and `start`
under the second.

## Security considerations

- A new pane is a shell, a new session a shell where nothing was
  exposed, and a close ends what runs in a pane. Each needs the
  token's write grant and, on the host, the owner's `--allow-sessions`
  or `--allow-close`; the hub checks the grant against the new pane's
  address and closes a pane the grant does not cover. The phone offers
  each only where the flags say so and the pane is writable, and takes
  the hub's refusal in words otherwise.
- The hosts' flags come through the relay: words matched exactly,
  unknown ones ignored. A relay that claims `sessions` or `close` only
  makes the phone offer the action; the hub's `404` or `403` is shown.
  A relay that hides a flag hides an action.
- A session name is checked on the phone against `[a-z0-9_-]{1,32}`
  and by the hub again. The host of a session and the window of a
  split come from the list's own rows, which passed the address
  grammar; the answer's address is used only when it passes the
  grammar and the re-read list holds it.
- Each is behind a confirm list or a box; nothing happens on one key.
  The menu offers `+ session` and `+ pane` while any host or row allows
  them; the pick is checked against the row under the cursor, and the
  hub checks again.
- Where a pane starts and what it begins with are picks, never typed
  text: a directory is one the listing told this token (the hub tells
  a writer only, and the host takes one only under a preview root the
  owner named, refusing any other), checked on the
  phone against the shape the hub asks (absolute, no empty, `.` or
  `..` segment, no trailing slash, 1024 bytes) and sent as a JSON
  string; home is a boolean; a starter is one of six fixed words, and
  a word of the flags column that is not one of them is never shown or
  sent. The agent resolves the directory under its roots and types the
  starter itself, so nothing the phone wrote reaches the new pane. A
  relay that invents `cwd`, `home` or a starter makes the phone offer
  a pick the hub refuses with `400`: the refusal is said and nothing is
  made (S39). Each field is offered, and so sent, only where the
  host's flags name it; a hub before them gets the body it always got.
  The split is still confirmed.
- The hub rate-limits creations and closes to one per two seconds per
  principal; the phone shows *Too many tries.*
- The hub and the host audit every one; nothing is logged on the
  phone.
