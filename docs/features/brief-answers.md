# Brief answers

A prompt sent from a keypad phone is answered on a keypad phone's
screen. With **Brief answers** on, a text sent from either build
to a pane that runs an AI CLI carries the wish for a short answer, and
the host's agent has the CLI's own prompt hook say so to the model, in
the agent's words and never in the phone's (the core's
[brief answers](https://github.com/notmarkopadjen/muxway/blob/main/docs/features/brief-answers.md)).
The answer comes in two or three sentences where that is enough.

## Using it

**Settings** has a box, *Brief answers*, under *Answers*: on the MIDP
2.0 build after the themes and the keyboard, on the MIDP 1.0 build
after the Text entries. It is **on by default** and kept in the record store. The box
is there only while a host of the list last read takes the wish (the
word `brief` in the third column of `GET /v1/hosts` in text mode);
before any list was read there is nothing to offer and the default
stands.

Nothing else changes: nothing is added to the text, nothing on the
screen says so, and the pane shows what was typed.

## The rule

A request carries `"brief": true` when all of these hold:

| | |
|---|---|
| it is a **text** | Send and Type from Reply, and on the 2.0 build a pick of the Commands list, which is a text. The Enter that follows is a key and never carries it; neither does any other key, a mail, or an answer to a question |
| the setting is on | |
| the pane runs an **AI CLI** | as the list names one: Claude, Codex, Gemini, Antigravity, OpenCode, Copilot, aider, goose, Amp, Cursor, by the pane's command or Claude's spark on its title (see [the pane view](pane-view.md#the-list)). The host's agent has a hint for six of them and types the text of the others as any text |
| its host lists `brief` | a hub older than the field refuses a body with a field it does not know, so the phone sends it only where the flag is |

Reply holds 500 characters, so a prompt is one request and the whole
of it carries the wish.

```http
POST /v1/panes/alice-laptop/work/0.0/input
X-Muxway-Token: <token>
Content-Type: application/json

{"text":"why did the build fail","brief":true}
```

```mermaid
sequenceDiagram
    participant P as Phone
    participant R as Relay
    participant H as Hub
    participant A as Host agent
    P->>R: GET /v1/hosts
    R-->>P: alice-laptop TAB online TAB ...|brief|...
    Note over P: Settings offers Brief answers, on
    P->>R: POST /v1/panes/alice-laptop/work/0.0/input {"text":"why did the build fail","brief":true}
    R->>H: the same, Authorization: Bearer
    H->>A: the text, and the wish
    Note over A: types the text as it is, the CLI's prompt hook adds the agent's own sentence
    H-->>R: 204
    R-->>P: 204 (200 ok through a WAP relay)
    P->>R: POST .../input?read=1 {"key":"Enter"}
    R-->>P: 200, the pane's screen
```

## The MIDP 1.0 build

The same setting and the same rule. The small build keeps no host
lines, so it reads the hosts listing as it always has (for the hosts
that are offline) and keeps, beside it, the names of the hosts whose
flags carry `brief`; the setting is offered while that list is not
empty. Its record store record is version 5: the 1.0 build has no
theme and writes `0` in its place, then the setting.

It fits under the 30 KiB cap because the 1.0 classes are compiled
without debugging information (`javac -g:none`: no line numbers, no
source file name): that freed 4209 bytes, and brief answers take 1131
of them. A stack trace from the small build names methods without
lines; nothing the phone shows or sends changes. The 2.0 build keeps
its line numbers. See
[the plan](../plans/2026-12-08-brief-answers-on-the-small-build.md).

## The relay

No new path. A relay that passes bodies through untouched needs no
change; one that lists the fields it lets through adds `brief` under
`POST /v1/panes/{address}/input`. See [running a relay](relay.md).

## Security considerations

- The wish is a boolean. No word of the phone's reaches the sentence
  the model is told: that sentence is the agent's own and fixed. The
  text is typed exactly as without the wish, and audited the same.
- It needs nothing beyond the write grant the text needs.
- The flag that offers it comes through the relay: a word matched
  exactly. A relay that invents it makes the phone send a field an
  older hub refuses with `400`; the phone says *The hub refused the
  request.*, the text is not typed, and no Enter follows it. A relay
  that hides it gets the texts without the wish.
- A key never carries it: the two bodies are built in two places, and
  the hub refuses the pair anyway.
- Through a plain-HTTP relay the body travels as every text does,
  with one more boolean in it; nothing secret is added.
