# Feature: brief answers on the MIDP 1.0 build

## 1. Goal

#70 asks for *Brief answers* **on both builds**. The 2.0 build has it
since [the round of 2026-12-05](2026-12-05-brief-projects-done-where.md);
the 1.0 build did not, because its JAR had 17 bytes left under the
30 KiB cap and the feature costs more than a kilobyte. This plan finds
the room without taking anything the small build has away, and turns
the feature on there with the same rule.

Out of scope: the list by project, the quiet mark and where a pane
starts (#71 to #73) stay off on the 1.0 build; they were decided for
the 2.0 build. The room found here would let them be weighed again.

## 2. Design

**The room.** The 1.0 classes were compiled with javac's default
debugging information: a line number table per method and the source
file's name per class. A phone never shows them; they only make a
stack trace name lines. `scripts/build.sh` compiles the 1.0 build with
`-g:none`; the 2.0 build keeps them.

| `out/muxway1.jar` | bytes |
|---|---|
| main, with line numbers | 30720 (0 under the cap) |
| main, `-g:none` | 26511 (4209 under) |
| brief answers on, with line numbers | 32089 (1369 over) |
| brief answers on, `-g:none` | 27642 (3078 under) |

**The feature** is the 2.0 build's, `Ui.BRIEF` true in the 1.0
profile, with one difference: the small build keeps no `Hosts` (its
list has no host lines). It already reads `GET /v1/hosts` after the
panes, for the hosts that are offline; it now also keeps the names of
the hosts whose third column carries the word `brief` (`Text.word`,
the matcher `Hosts.flag` now calls too). `brief()` and the Settings
offer read that list on the 1.0 build and `Hosts` on the 2.0 build.
The list is emptied before every hosts call, so a failed call offers
nothing and sends no wish.

**The record.** The 1.0 build wrote version 3. It now writes version
5: `0` where the theme goes (it has none), then the setting, as the
2.0 build's version 5 did. A version 3 record reads as on, as on the
2.0 build.

**Settings.** The box *Brief answers* under *Answers* goes before the
Keys line, after the Text entries, while a host lists the flag.

```mermaid
sequenceDiagram
    participant P as Phone (MIDP 1.0)
    participant R as Relay
    participant H as Hub
    P->>R: GET /v1/panes
    R-->>P: rows (the program column names claude)
    P->>R: GET /v1/hosts
    R-->>P: alice-laptop TAB online TAB mail|later|brief
    Note over P: brief hosts = [alice-laptop]; Settings offers Brief answers, on
    P->>R: POST /v1/panes/alice-laptop/work/0.0/input {"text":"why","brief":true}
    R->>H: the same
    H-->>R: 204
    R-->>P: 200 ok (WAP relay)
    P->>R: POST .../input?read=1 {"key":"Enter"}
```

## 3. Protocol and API changes

None. The requests are the 2.0 build's: `brief` beside `text` under
`POST /v1/panes/{address}/input` (`docs/protocol/v1.md` of the core),
and the word `brief` of the hosts listing's third column. The core's
half is merged (muxway#428, muxway#442).

## 4. Security analysis

- **Abuse gains nothing new.** The wish is a boolean; the sentence the
  model is told is the agent's own. The text is typed and audited as
  without it.
- **Grants.** The write grant the text needs; no other.
- **Input across the trust boundary.** The hosts listing comes through
  the relay. A word is matched whole (`briefly` is not `brief`). A
  relay that invents the flag for an older hub makes the hub refuse
  the body with `400`: the phone says so, the text is not typed and
  no Enter follows (S36 on both builds). A relay that hides it gets
  texts without the wish.
- **A key never carries it**: the key's body is built apart (S36).
- **The plain-HTTP path (MIDP 1.0, WAP).** The body carries one more
  boolean in the clear; nothing secret is added, and the token is the
  phone's scoped one as before.
- **No debugging information** in the 1.0 classes weakens nothing:
  the build check (`check-midp1.sh`) and ProGuard's preverification
  run as before.
- Nothing new is logged; the trace says `Brief on`, `off` or
  `not offered`.

## 5. Privacy check

The tests use the harness's synthetic host and panes. No real host,
person or service in the code, docs or screenshots.

## 6. Test plan

| # | Test | Kind | Expected |
|---|------|------|----------|
| S36 | brief not to a shell pane, not to a host without the flag, never with a key; a relay that claims the flag for a hub that refuses it; no setting without the flag. Now the same on both builds | e2e-security | the bodies at the relay; the refusal said, nothing typed, no Enter |
| F54 | on by default, the text carries it and Enter does not; off in Settings, kept off across a restart. Now on both builds | e2e-ui (`sent`, `settings`, `kept`) | the bodies at the relay |
| U | `Text.word` (whole words, spaces, a longer word, empty); a 1.0-shaped version 5 record | unit | as written |
| all | the whole suite on both builds | all | green; the 1.0 JAR under 30720 bytes |

## 7. Documentation

`docs/features/brief-answers.md` (the 1.0 build section), `README.md`
(both builds), `docs/ARCHITECTURE.md` (the build without debugging
information, the flag read on both builds).

## 8. Implementation steps

1. `-g:none` for the 1.0 build; measure.
2. `Text.word`; the 1.0 build's brief hosts; the record; `Ui.BRIEF`.
3. S36 and F54 without their 1.0 branches; unit cases.
4. Docs; the whole suite.

---

## Review (after implementation)

- [x] Diff matches the plan, deviations explained here
- [x] Security rules (AGENTS.md section 2) hold
- [x] Privacy check passed: `scripts/prepush-check.sh` clean and diff read
- [x] Docs and diagrams updated

No deviations. The plan was written for this pull request together
with the code, at the owner's request to finish #70; it is in the pull
request for review.

## Test run

See the pull request.
