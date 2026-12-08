package muxway;

/** What differs in the MIDP 2.0 build. */
final class Ui {
    static final String PROFILE = "MIDP-2.0";
    // Pane lines fetched per read: enough to scroll back a little, little
    // enough for the phone's heap and a slow link.
    static final int LINES = 120;

    // Unicode from the hub; these phones can show it.
    static final int TEXT = 0;

    // The inbox of what waits across hosts, and answers to a question's choices.
    static final boolean INBOX = true;

    // Talk groups and mail counts from the listing's two trailing columns.
    static final boolean TALK = true;

    // Later and Wake on a pane's menu, and the wake of a parked pane as it opens.
    static final boolean LATER = true;

    // The folder and the status after the name, from the listing's last two columns.
    static final boolean NAMES = true;

    // Messages from the feed, a pane's mail and mailing it.
    static final boolean MAIL = true;

    // A line per host with its flags, Auto on the list, + session, + pane and Close.
    static final boolean HOSTS = true;

    // The pane canvas in amber, green or paper.
    static final boolean THEME = true;

    // The Commands list: a program's starters, sent with Enter.
    static final boolean COMMANDS = true;

    // The warm-up while a pane view has nothing of its own and a request runs.
    static final boolean WARMUP = true;

    // Desk on the list's menu: the desk's focused pane opened from the hub's desk.
    static final boolean DESK = true;

    // The pane known by its id from the listing's last column, checked against every read's Muxway-Pane,
    // and followed to its new address when the host renumbers.
    static final boolean IDS = true;

    // An alert shown in its turn, after the screen changes asked for before it; in trace mode traced once it is
    // on screen and once it has gone, by a thread that watches it.
    static final boolean ALERT_SERIAL = true;

    // The grid the screen gives: in the foot of the overlay, where a phone can be asked what it
    // measured, and in the trace, where a test can. A wide screen is the reason it is worth saying.
    static final boolean GRID = true;

    // Brief answers: a text to an AI CLI carries the wish for a short answer, by a setting, on a host that takes it.
    static final boolean BRIEF = true;

    // The list by project inside a host, and the directory's colour the hub names, as a bar on the row
    // and in the overlay.
    static final boolean PROJECTS = true;

    // The quiet mark of an AI CLI whose turn ended, from the listing's done_at column.
    static final boolean DONE = true;

    // + pane asks where the pane starts and what it begins with, where the host's flags say it takes that.
    static final boolean WHERE = true;

    // Two panes side by side or one above the other on a screen wide enough for both, the guideline's
    // tiles; one has the focus and takes every key.
    static final boolean TILES = true;

    // Direct typing: on a phone with a full keyboard every key goes to the focused pane as it is pressed.
    static final boolean DIRECT = true;

    private Ui() {
    }
}
