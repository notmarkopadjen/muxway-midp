# Two tiles: a second pane beside the first

A screen wide enough shows two panes at once, as the larger clients' tiles
do (the core's `docs/ui-guideline.md`, *tiles*): an agent in one and its
build in the other, or two agents. One tile has the **focus** and takes
every key; the other is only watched. MIDP 2.0 build only.

The reason is a Nokia E90 Communicator, whose inner screen is 800x352: by
the phone's own count twelve rows of about ninety characters, half of it
empty whenever a pane's rows are short.

## Using it

| Do | With |
|---|---|
| open a second pane beside the one in view | **Split** on the menu, then pick the pane from the list; it opens in the second place and takes the focus |
| move the focus to the other tile | `4` or `6`; **Other pane** on the menu while a full keyboard [types direct](direct.md), and only once the keys typed have gone |
| side by side, or one above the other | **Arrange** on the menu; the phone keeps the choice |
| close the tile that has not got the focus | **Unsplit** on the menu |

Everything else is the [pane view](pane-view.md)'s and acts on the focused
tile: `5` Reply, `0` Keys, `3` Image, the green call key, the menu, the
lens. The joystick's left and right step the focused tile to the list's
neighbours and step over the pane the other tile shows. `1`, Auto and the
read after an input refresh both tiles.

The focused tile has a bar of the ink along its top. With the overlay up
(`#`, on both tiles at once) the focused tile's two rows are inverted as
ever and the other's are plain, each with its own name, scroll position
and grid.

**Split** is on the menu only where two tiles fit: a screen that measures
at least 40 columns, counted in widths of `M` as the overlay's grid is.
The E90's inner screen has it (57), its cover screen (21) has not. Picking
the pane already in view answers *That pane is open already.* and changes
nothing, which is also the way back out of the picker.

Back to the list ends the split, and a pane opened from the list, the
inbox or the desk opens alone. The app starts with one pane: the second
tile is not stored, and the phone never writes the
[desk](desk.md).

### What each arrangement holds

On the E90's inner screen, from the grid the phone itself reports
(`57x12`, a floor: its face is proportional and prose runs to about
ninety characters a row):

| Arrangement | Each tile | A terminal row of ninety characters |
|---|---|---|
| side by side (the first choice, as the guideline has it for a wide screen) | about 45 characters by 12 rows | cut in two |
| one above the other | about 90 characters by 5 or 6 rows | whole |

Neither is free, which is why there are two.

### When the screen changes

The view asks the canvas for its size at every paint. A phone that opens
onto a second screen (the E90's cover) is measured again: on a screen too
narrow for two tiles the focused one is drawn alone and read alone, `4`
and `6` still move between the two panes, and both are drawn again when
the wide screen is back.

## How it works

Each tile is a pane view of its own, with its own rows, lens, scroll
position and menu, and each knows the other. The one on the display has
the focus: it takes the keys and paints both, each in its share of the
canvas with a line between them. Moving the focus puts the other one on
the display. Every action the app has (Reply, Keys, Image, Later, Close,
Mail) acts on the view on the display, so none of them knows about tiles.

```mermaid
classDiagram
    class Muxway {
        PaneView view
        focus()
        read()
        side()
    }
    class PaneView {
        PaneView other
        int slot
        boolean column
        String tag
        paint(Graphics)
        keyPressed(int)
    }
    Muxway --> PaneView : view, the focused tile
    PaneView --> PaneView : other
```

A refresh reads the focused pane and then the other, one request after
the other on the one network thread, each with its own `ETag` and its own
[pane id](pane-view.md) checked. An input's own answer (`?read=1`)
redraws the focused tile at once; the other waits for the next refresh.

```mermaid
sequenceDiagram
    participant U as Owner
    participant M as Muxway
    participant R as Relay
    participant H as Hub
    U->>M: 1 (refresh), or the timer
    M->>R: GET /v1/panes/{focused} (X-Muxway-Token)
    R->>H: the same, HTTPS
    H-->>R: rows, ETag, Muxway-Pane
    R-->>M: rows
    M->>M: focused tile drawn
    M->>R: GET /v1/panes/{other}
    R->>H: the same, HTTPS
    H-->>R: rows, ETag, Muxway-Pane
    R-->>M: rows
    M->>M: other tile drawn
    U->>M: 5, text, Send
    M->>R: POST /v1/panes/{focused}/input, then Enter with ?read=1
    Note over M: the focus cannot move until both are answered
```

**A split doubles the bytes of every refresh.** Through a relay that
forwards no `If-None-Match` there is no `304` to save them, and Auto's
interval does not change. On a metered link that is worth knowing before
turning Auto on with two tiles.

## Security considerations

No new request, path, header or grant: the same pane read, twice. A relay
built from [the relay page](relay.md) needs no change.

What this feature adds is the chance of the owner's own keys landing in
the wrong pane, and a pane is a shell. So:

- Exactly one tile has the focus, and it is marked at every moment: the
  bar, or with the overlay up the inverted header.
- Every input goes to the pane on the display. Reply, Keys and Image
  are screens of their own, and the focus moves only by `4` and `6` on
  the pane view, so a form opened on one pane cannot be sent to the
  other.
- A text and its Enter are two requests. **While any job but a timer's
  read is on its way the focus does not move** (the key is ignored), so
  the two halves of one input can never reach two panes.
- Moving the focus sends nothing.
- The tile without the focus cannot be typed into at all, whatever its
  token grants; a tile the token can only read offers no Reply, Keys or
  Image when it has the focus, as one pane does not.

The second pane's rows, name and title are as hostile as the first's and
are treated the same: cut, made printable, and drawn inside the tile's
own clip rectangle, so nothing of one pane can be painted over the other.
The pane id of every answer is checked per tile. A stranger answering at
the other tile's address, or that pane gone (`404`, `403`), closes that
tile with *The other pane is gone.* and draws nothing of it; the focused
pane stays as it is. A refused token ends both, as it ends one.

The trace names the tiles by address, as it names a pane today. Between
the phone and the relay the same token travels in the clear on twice the
requests (see [the relay page](relay.md)); nothing new is exposed.
