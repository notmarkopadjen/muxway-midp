package muxway;

/** What differs in the MIDP 1.0 build, for phones like a 96x65 Nokia. */
final class Ui {
    static final String PROFILE = "MIDP-1.0";
    // Pane lines fetched per read: enough to scroll back a little, little
    // enough for the phone's heap and a slow link.
    static final int LINES = 40;

    // Latin-1 from the hub: these phones have no glyphs for lines and bullets.
    static final int TEXT = 1;

    // The inbox and its answers: a screen, a job and a parser the 30 KiB JAR has no room for.
    static final boolean INBOX = false;

    // Talk groups and mail counts: a class and a few joins the cap has no room for either.
    static final boolean TALK = false;

    // A parked pane shows its mark; the command and the wake need bytes the cap has not got.
    static final boolean LATER = false;

    // The folder and the status after the name: columns the 96x65 row has no room for.
    static final boolean NAMES = false;

    // Messages and mail: two screens and their parsers, far over the cap.
    static final boolean MAIL = false;

    // Host lines and the writes that need the hosts' flags: the same.
    static final boolean HOSTS = false;

    // The screen is monochrome: black on white stays.
    static final boolean THEME = false;

    // The Commands list: fifty strings the cap has no room for.
    static final boolean COMMANDS = false;

    // The warm-up while a pane view has nothing of its own: the 96x65 box stays blank, the bytes are not there.
    static final boolean WARMUP = false;

    // The desk's focused pane from the list's menu: a request and a reader the cap has no room for.
    static final boolean DESK = false;

    // The pane known by its id and followed on a renumber: a column, a header, a check and a follow,
    // over the cap (see docs/plans/2026-11-07-pane-id.md); the pane is known by its address.
    static final boolean IDS = false;

    // An alert shown in its turn after the screen changes before it, and in trace mode watched as it comes and
    // goes: a Runnable and a thread the cap has no room for. The alert is shown at once and traced as it is
    // called for, and the tests give the screen a moment after dismissing one.
    static final boolean ALERT_SERIAL = false;

    // The measured grid in the overlay's foot and the trace: 96x65 has neither the room to show it
    // nor the bytes to carry it, and one screen is the only screen this build has ever had.
    static final boolean GRID = false;

    // Brief answers: the setting, the hosts that list the flag, and the AI CLIs' names, in the room
    // the build found by compiling without debugging information
    // (see docs/plans/2026-12-08-brief-answers-on-the-small-build.md).
    static final boolean BRIEF = true;

    // The list by project with the directory's colour, the quiet mark of a turn that ended, and the
    // question where a new pane starts: decided for the 2.0 build when the JAR had 45 bytes left
    // (see docs/plans/2026-12-05-brief-projects-done-where.md).
    static final boolean PROJECTS = false;
    static final boolean DONE = false;
    static final boolean WHERE = false;
    static final boolean TILES = false;
    static final boolean DIRECT = false;

    private Ui() {
    }
}
