package muxway;

import javax.microedition.lcdui.Canvas;
import javax.microedition.lcdui.Font;
import javax.microedition.lcdui.Graphics;
import javax.microedition.lcdui.Image;

/**
 * One pane, drawn like a terminal over the whole screen: its last rows in a
 * monospace font, bottom-aligned, with the rows a lens pinned under them.
 * Title and scroll position are an overlay shown on #. The size is taken
 * from the first full paint, because Canvas.getWidth binds to a class MIDP
 * 1.0 phones do not have it on. Rows arrive on the network thread and are
 * drawn on the phone's, so shaping and scrolling hold the view's lock,
 * and nothing asks for a repaint while holding it: on a real phone
 * repaint() takes the display's own lock, the one paint() runs under.
 */
final class PaneView extends Canvas {
    static final int ENTER = 1, REPLY = 2, KEYS = 3, REFRESH = 4, IMAGE = 5, INBOX = 6, PREVIOUS = 7, NEXT = 8, MESSAGES = 9,
        FOCUS = 10;
    // A screen this many columns wide (widths of M) has room for two tiles.
    static final int WIDE = 40;

    // The green call key on Nokia phones; it sends Enter.
    private static final int SEND_KEY = -10;

    private final Font font = Font.getFont(Font.FACE_MONOSPACE, Font.STYLE_PLAIN, Font.SIZE_SMALL);
    // The overlay's name while the pane is parked; the phone gives its plain face when it has no italics.
    private Font italic;
    private final Image[] frames;
    private final Muxway app;
    // The canvas's colours; MIDP 2.0 build only, the 1.0 build is black on white.
    Theme theme;

    String title = "";
    // What the list called the pane; the overlay shows it.
    String name = "";
    String address = "";
    // The pane's id from the list, what the view knows its pane by; empty for a hub without ids. Set at open;
    // MIDP 2.0 build only, dropped from the 1.0 build for the bytes.
    String id;
    boolean writable;
    // What the pane waits for, as the list marked it: ? ! z v, zz, zz !, or a space.
    String mark = " ";
    // The host takes files for this pane, as the probe found.
    boolean inbox;
    // The colour of the pane's directory: the table's index and one, 0 for none; the overlay leads with it.
    // And whether the pane runs an AI CLI, as the list names one. MIDP 2.0 build only.
    int hue;
    boolean ai;
    // Parked for later by its owner; the overlay says so.
    boolean later;
    // True once the view holds rows of its own; before that it draws the warm-up or nothing, never a borrowed screen.
    private boolean lit;
    private boolean warmed;
    Lens[] lenses = new Lens[0];
    // The program in the pane, as the hub named it; Auto picks a lens by it first.
    String command = "";
    // Wrap width in columns; 0 fits the screen by measured pixels.
    int cols;
    // 0 asks every lens, 1 none, 2 and up forces one lens by its number.
    int mode;

    private String[] raw = new String[0];
    private String[] body = new String[0];
    private String[] pinned = new String[0];
    private int shapedCols = -1;
    private int shapedWidth = -1;
    private int[] shapedWidths;
    // Pixel width of each character below 256, measured on the paint thread.
    private int[] widths;
    private int offset;
    private boolean reveal;
    private boolean info;
    private int width;
    private int height;
    private int frame = -1;

    // Two tiles (MIDP 2.0 build only): the pane drawn beside this one, each the other's. Both are
    // canvases; the one on the display has the focus, takes the keys and paints the two of them. A
    // tile keeps its place (0 first: left or top) whichever has the focus.
    PaneView other;
    int slot;
    // One above the other; side by side when false.
    boolean column;
    // What the menu offers for tiles: 0 nothing, 1 Split, 2 Unsplit and Arrange. The app's to keep.
    int menu;
    // The last ETag of this tile's read, kept while the other tile has the focus.
    String tag;
    // The whole canvas, which both tiles share: a tile's own width and height are its share of it.
    private static int fullW, fullH;
    private int tx, ty;
    // True while a tile paints its own rows inside the view's paint.
    private boolean inner;
    private int shapedHeight;

    PaneView(Image[] frames, Muxway app) {
        this.frames = frames;
        this.app = app;
        if (Ui.LATER) {
            italic = Font.getFont(Font.FACE_MONOSPACE, Font.STYLE_ITALIC, Font.SIZE_SMALL);
        }
    }

    /** True when the screen has room for a second tile; false before the first paint. */
    boolean wide() {
        int w = font.charWidth('M');
        return w > 0 && fullW / w >= WIDE;
    }

    /** True while two tiles are drawn: a second pane is open and the screen has room for both. */
    boolean two() {
        return other != null && wide();
    }

    /** Gives each tile its share of the canvas: all of it, or a half with a line between the two. */
    private void layout() {
        PaneView o = two() ? other : null;
        if (o == null) {
            place(0, 0, fullW, fullH);
            return;
        }
        PaneView a = slot == 0 ? this : o, b = slot == 0 ? o : this;
        if (column) {
            int h = (fullH - 1) / 2;
            a.place(0, 0, fullW, h);
            b.place(0, h + 1, fullW, fullH - h - 1);
        } else {
            int w = (fullW - 1) / 2;
            a.place(0, 0, w, fullH);
            b.place(w + 1, 0, fullW - w - 1, fullH);
        }
        if (widths != null) {
            o.widths = widths;
        } else if (o.widths != null) {
            widths = o.widths;
        }
        o.theme = theme;
    }

    private void place(int x, int y, int w, int h) {
        tx = x;
        ty = y;
        width = w;
        height = h;
    }

    /** Columns that fit, or 0 before the first paint. */
    int columns() {
        int w = font.charWidth('M');
        return width > 0 && w > 0 ? Math.max(8, width / w) : 0;
    }

    /**
     * The grid as the view is using it: the width Settings fixed, or the columns measured when it
     * is 0 and rows are wrapped by their pixels, and the rows that fit. Asked for by the overlay
     * and the trace, so a screen nobody has seen says what it gives.
     */
    private String grid() {
        return (cols > 0 ? cols : columns()) + "x" + rows();
    }

    /** True once the first paint has measured the screen, and the font when rows are wrapped by pixels. */
    boolean ready() {
        return width > 0 && (cols > 0 || widths != null);
    }

    void setText(String text) {
        String[] all = Text.split(text, '\n');
        int n = all.length;
        while (n > 0 && all[n - 1].length() == 0) {
            n--;
        }
        Trace.show(title + ": " + text);
        synchronized (this) {
            if (Ui.WARMUP) {
                lit = true;
            }
            raw = new String[n];
            System.arraycopy(all, 0, raw, 0, n);
            offset = 0;
            shape();
        }
        show();
    }

    /** The waiting mark in the top right corner; -1 hides it. */
    void busy(int step) {
        frame = step;
        repaint();
    }

    /** Changes the view (see mode) and redraws. */
    void setMode(int m) {
        synchronized (this) {
            mode = m;
            shape();
        }
        show();
    }

    private void toggleReveal() {
        synchronized (this) {
            reveal = !reveal;
            // What was hidden sits at the bottom: show it.
            offset = 0;
            shape();
        }
        show();
    }

    private synchronized void shape() {
        String[][] shaped = null;
        if (mode >= 2 && mode - 2 < lenses.length) {
            shaped = lenses[mode - 2].shape(raw, reveal, true);
        } else if (mode == 0) {
            for (int i = 0; i < lenses.length && shaped == null; i++) {
                if (lenses[i].runs(command)) {
                    shaped = lenses[i].shape(raw, reveal, true);
                }
            }
            for (int i = 0; i < lenses.length && shaped == null; i++) {
                shaped = lenses[i].shape(raw, reveal, false);
            }
        }
        shapedCols = cols;
        shapedWidth = width;
        shapedWidths = widths;
        body = wrap(shaped == null ? raw : shaped[0]);
        pinned = wrap(shaped == null ? new String[0] : shaped[1]);
        offset = Math.min(offset, Math.max(0, body.length - bodyRows()));
    }

    /** At the set columns, or by pixels: the phone's "monospace" face is not. */
    private String[] wrap(String[] rows) {
        if (cols > 0) {
            return Text.wrap(rows, cols);
        }
        return widths == null ? rows : Text.wrap(rows, widths, widths['M'], width);
    }

    private int rows() {
        return Math.max(1, height / font.getHeight());
    }

    private int pinRows() {
        return Math.min(pinned.length, rows() / 2);
    }

    private int bodyRows() {
        return rows() - pinRows();
    }

    /** What is on screen, top to bottom: the body ends where the pinned rows start. */
    private synchronized String[] visible() {
        int n = rows(), pin = pinRows(), top = n - pin;
        String[] out = new String[n];
        int last = body.length - offset;
        for (int i = 0; i < top; i++) {
            int j = last - top + i;
            out[i] = j >= 0 && j < body.length ? body[j] : "";
        }
        for (int i = 0; i < pin; i++) {
            out[top + i] = pinned[pinned.length - pin + i];
        }
        return out;
    }

    private void show() {
        trace();
        repaint();
        if (Ui.TILES) {
            // A tile that is not on the display is painted by the one that is.
            PaneView o = other;
            if (o != null) {
                o.repaint();
            }
        }
    }

    private void trace() {
        if (Trace.on) {
            String[] v = visible();
            // The focused tile's rows are the pane screen's, as with one pane; the other tile's say whose they are.
            StringBuffer s = new StringBuffer(Ui.TILES && app.view != this && app.view != null && app.view.other == this ? "Side: " : "Rows: ");
            for (int i = 0; i < v.length; i++) {
                if (i > 0) {
                    s.append('\n');
                }
                s.append(v[i]);
            }
            Trace.show(s.toString());
        }
    }

    /**
     * The canvas on the display paints the view: itself, or the two tiles, each through paint() again in
     * its own share of the canvas, then the line between them and the focus bar. MIDP 2.0 build only.
     */
    private void both(Graphics g) {
        // Asked of the canvas at every paint, so a second screen taking over (a phone that opens) is measured
        // again, smaller or larger. The 1.0 build takes its size from the clip: its phones have no such call.
        int cw = getWidth(), ch = getHeight();
        if (cw > 0 && ch > 0 && (cw != fullW || ch != fullH)) {
            fullW = cw;
            fullH = ch;
            Trace.show("Screen " + cw + "x" + ch);
        }
        layout();
        PaneView o = two() ? other : null;
        if (o != null) {
            o.tile(g);
            g.setColor(theme.ink);
            if (column) {
                g.fillRect(0, o.slot == 0 ? o.height : height, fullW, 1);
            } else {
                g.fillRect(o.slot == 0 ? o.width : width, 0, 1, fullH);
            }
        }
        tile(g);
        if (o != null) {
            // What the first tile painted measured the font for both.
            if (o.widths == null) {
                o.widths = widths;
                repaint();
            }
            if (!info) {
                // The focused tile: a bar of the ink along its top. With the overlay up its header says it.
                g.setColor(theme.ink);
                g.fillRect(tx, ty, width, 2);
            }
        }
    }

    /** This tile in its share of the canvas. MIDP 2.0 build only. */
    private void tile(Graphics g) {
        g.translate(tx, ty);
        g.setClip(0, 0, width, height);
        inner = true;
        paint(g);
        inner = false;
        g.translate(-tx, -ty);
        g.setClip(0, 0, fullW, fullH);
    }

    protected void paint(Graphics g) {
        if (Ui.TILES && !inner) {
            both(g);
            return;
        }
        if (!Ui.TILES && g.getClipX() == 0 && g.getClipY() == 0) {
            width = Math.max(width, g.getClipWidth());
            height = Math.max(height, g.getClipHeight());
        }
        if (widths == null && width > 0 && cols == 0) {
            int[] measured = new int[256];
            for (int c = 0; c < measured.length; c++) {
                measured[c] = font.charWidth((char) c);
            }
            widths = measured;
        }
        if (Ui.TILES && shapedHeight != height) {
            // A tile's height changes with the arrangement: the rows that fit are counted again.
            shapedHeight = height;
            shapedWidth = -1;
        }
        if (shapedCols != cols || shapedWidth != width || shapedWidths != widths) {
            shape();
            if (Ui.GRID) {
                Trace.show("Grid: " + grid() + " in " + width + "x" + height);
            }
            trace();
        }
        int w = width, h = height, lh = font.getHeight(), n = rows();
        int y0 = h - n * lh;
        g.setColor(Ui.THEME ? theme.bg : 0xffffff);
        g.fillRect(0, 0, w, h);
        g.setColor(Ui.THEME ? theme.ink : 0x000000);
        g.setFont(font);
        if (Ui.WARMUP && !lit) {
            if (frame >= 0) {
                warmUp(g, w, h);
            }
        } else {
            String[] v = visible();
            for (int i = 0; i < n; i++) {
                g.drawString(v[i], 0, y0 + i * lh, Graphics.TOP | Graphics.LEFT);
            }
        }
        if (info) {
            String lead = lead();
            if (Ui.PROJECTS && hue > 0) {
                // Room for the directory's bar, drawn below once the row is.
                lead = " " + lead;
            }
            String shown = name.length() > 0 ? name : title;
            // The right end says read-only where the token cannot write; a header says so on every client.
            String right = Ui.NAMES && !writable ? "read-only" : null;
            if (Ui.LATER && later) {
                // The mark and the slant are the only signs of a parked pane.
                if (right != null && font.stringWidth(lead + " " + right) + italic.stringWidth(shown) > width) {
                    right = null;
                }
                bar(g, y0, lead, right);
                g.setColor(Ui.THEME ? (Ui.TILES && aside() ? theme.ink : theme.bg) : 0xffffff);
                g.setFont(italic);
                g.drawString(shown, font.stringWidth(lead), y0, Graphics.TOP | Graphics.LEFT);
                g.setFont(font);
                g.setColor(Ui.THEME ? theme.ink : 0x000000);
            } else {
                bar(g, y0, lead + shown, right);
            }
            if (Ui.PROJECTS && hue > 0) {
                // The directory's colour as on every client: a bar of it before the name, on the theme's ground.
                g.setColor(theme.bg);
                g.fillRect(0, y0, font.charWidth(' '), lh);
                g.setColor(theme.hue(hue - 1));
                g.fillRect(1, y0, Math.min(3, font.charWidth(' ') - 1), lh);
                g.setColor(theme.ink);
            }
            int last = body.length - offset;
            int first = Math.max(0, last - bodyRows());
            bar(g, y0 + (n - 1) * lh, (first + 1) + "-" + last + "/" + body.length
                    + (Ui.GRID ? " " + grid() : ""),
                "1 2/8" + (Files.ANY ? " 3" : "") + " 5" + (Ui.MAIL ? " 7" : "") + (Ui.INBOX ? " 9" : "") + " 0 # *");
        }
        if (Ui.DIRECT) {
            corner(g);
        }
        if (frame >= 0 && Ui.THEME) {
            // A turning ring in the ink, as the other clients draw working.
            g.setColor(theme.ink);
            g.drawArc(w - 9, 1, 7, 7, (frame * 45) % 360, 270);
        } else if (frame >= 0 && frames != null && frames.length > 0) {
            g.drawImage(frames[frame % frames.length], w, 0, Graphics.TOP | Graphics.RIGHT);
        }
    }

    /**
     * The tube coming on while a request runs and the view has no rows of its
     * own: a line at mid-height, half the width then whole, opening into a
     * band and settling to a line until the rows come. In the ink, 150 ms
     * a step with the spinner. MIDP 2.0 build only.
     */
    private void warmUp(Graphics g, int w, int h) {
        if (!warmed) {
            warmed = true;
            Trace.show("Warm-up");
        }
        int step = Math.min(frame, 4);
        int wide = step == 0 ? w / 2 : w;
        int tall = step == 2 ? 3 : step == 3 ? 5 : 1;
        g.fillRect((w - wide) / 2, h / 2 - tall / 2, wide, tall);
    }

    /** The overlay's top row before the name: the write mark, then what the pane waits for. */
    private String lead() {
        String lead = writable ? "> " : "  ";
        if (Ui.NAMES && mark.trim().length() > 0) {
            lead += mark + " ";
        }
        return lead;
    }

    /** True for the tile that has not got the focus. MIDP 2.0 build only. */
    private boolean aside() {
        return other != null && app.view != this;
    }

    /** One inverted row of the overlay; the hint on the right only when both fit. */
    private void bar(Graphics g, int y, String left, String right) {
        // Of two tiles only the focused one's rows are inverted: the other's are plain, so the header says where the keys go.
        g.setColor(Ui.THEME ? (Ui.TILES && aside() ? theme.bg : theme.ink) : 0x000000);
        g.fillRect(0, y, width, font.getHeight());
        g.setColor(Ui.THEME ? (Ui.TILES && aside() ? theme.ink : theme.bg) : 0xffffff);
        g.drawString(left, 0, y, Graphics.TOP | Graphics.LEFT);
        if (Ui.DIRECT) {
            if (right != null && right.startsWith("1 2/8") && typing()) {
                // The foot's key hints are not true while the keys are the pane's.
                right = "direct " + (keyboard != null ? "kbd" : "wide");
            }
        }
        if (right != null && font.stringWidth(left + " " + right) <= width) {
            g.drawString(right, width, y, Graphics.TOP | Graphics.RIGHT);
        }
        g.setColor(Ui.THEME ? theme.ink : 0x000000);
    }

    protected void keyPressed(int key) {
        if (Ui.DIRECT) {
            if (typing()) {
                type(key);
                return;
            }
        }
        if (Ui.TILES && other != null && (key == KEY_NUM4 || key == KEY_NUM6)) {
            // Read as digits before the game actions some phones give them: the focus moves, nothing is sent.
            app.shortcut(FOCUS);
            return;
        }
        switch (key) {
        case KEY_NUM1:
            app.shortcut(REFRESH);
            return;
        case KEY_NUM2:
            scroll(1);
            return;
        case KEY_NUM8:
            scroll(-1);
            return;
        case KEY_NUM3:
            if (Files.ANY && writable) {
                app.shortcut(IMAGE);
            }
            return;
        case KEY_NUM5:
            if (writable) {
                app.shortcut(REPLY);
            }
            return;
        case KEY_NUM0:
            if (writable) {
                app.shortcut(KEYS);
            }
            return;
        case KEY_NUM9:
            if (Ui.INBOX) {
                app.shortcut(INBOX);
            }
            return;
        case KEY_POUND:
            info = !info;
            if (Ui.TILES && other != null) {
                other.info = info;
            }
            String said = "Info " + (info ? "on" : "off") + (Ui.LATER && later ? " italic" : "");
            if (Ui.NAMES) {
                said += ": " + lead() + (name.length() > 0 ? name : title) + (writable ? "" : " read-only");
                if (Ui.PROJECTS && hue > 0) {
                    said += " hue " + Theme.HUES[hue - 1];
                }
            }
            Trace.show(said);
            repaint();
            return;
        case KEY_STAR:
            toggleReveal();
            return;
        case SEND_KEY:
            if (writable) {
                app.shortcut(ENTER);
            }
            return;
        }
        if (Ui.MAIL && key == KEY_NUM7) {
            app.shortcut(MESSAGES);
            return;
        }
        int action = getGameAction(key);
        if (action == UP) {
            scroll(1);
        } else if (action == DOWN) {
            scroll(-1);
        } else if (action == LEFT) {
            app.shortcut(PREVIOUS);
        } else if (action == RIGHT) {
            app.shortcut(NEXT);
        }
    }

    protected void keyRepeated(int key) {
        if (Ui.DIRECT) {
            if (typing()) {
                type(key);
                return;
            }
        }
        if (key == KEY_NUM2 || key == KEY_NUM8) {
            keyPressed(key);
        } else {
            int action = getGameAction(key);
            if (action == UP || action == DOWN) {
                keyPressed(key);
            }
        }
    }

    private void scroll(int by) {
        synchronized (this) {
            int next = Math.max(0, Math.min(offset + by, Math.max(0, body.length - bodyRows())));
            if (next == offset) {
                return;
            }
            offset = next;
        }
        show();
    }

    /**
     * True when the phone is on a full keyboard: a screen wide enough for two tiles, which is a phone opened
     * onto its keys, and the phone's own word where it has one. The screen is asked even where the phone
     * says FullKeyboard: closed onto its cover screen it is a keypad, whose digits must stay shortcuts.
     * MIDP 2.0 build only.
     */
    boolean keyboard() {
        if (!asked) {
            asked = true;
            keyboard = System.getProperty("com.nokia.keyboard.type");
        }
        return (keyboard == null || keyboard.equals("FullKeyboard")) && wide();
    }

    /** True while keys are typed into the pane as they are pressed. MIDP 2.0 build only. */
    boolean typing() {
        return direct && writable && keyboard();
    }

    /**
     * A key while typing direct: a printable character is text, the rest are names from a fixed table.
     * A key the table has not got sends nothing and its code is shown beside the block. No sequence is composed
     * here: what is not text or a name does not leave the phone.
     */
    private void type(int key) {
        String name = null;
        if (strange) {
            strange = false;
            repaint();
        }
        if (key >= 0x20 && key != 0x7f && (key < 0x80 || key > 0x9f) && key <= 0xffff) {
            app.typed(this, "t" + (char) key);
            return;
        }
        if (key == 8 || key == -8) {
            name = "BSpace";
        } else if (key == 10 || key == 13 || key == SEND_KEY) {
            name = "Enter";
        } else if (key == 9) {
            name = "Tab";
        } else if (key == 27) {
            name = "Escape";
        } else if (key >= 1 && key <= 26) {
            name = "C-" + (char) ('a' + key - 1);
        } else if (key < 0) {
            int action = 0;
            try {
                action = getGameAction(key);
            } catch (IllegalArgumentException e) {
                // Not a key of this phone's table.
            }
            name = action == UP ? "Up" : action == DOWN ? "Down" : action == LEFT ? "Left" : action == RIGHT ? "Right"
                : action == FIRE ? "Enter" : null;
        }
        if (name != null) {
            app.typed(this, "k" + name);
        } else {
            unknown = key;
            strange = true;
            Trace.show("Key " + key);
            repaint();
        }
    }

    // Direct typing (MIDP 2.0 build only): the wish for this view, from the setting or the menu. It is
    // active only for a writable pane on a full keyboard, see typing().
    boolean direct;
    // Which entries the menu has for it: 0 none, 1 Direct, 2 Shortcuts and Next pane, 3 those and Other pane.
    int keysMenu;
    // The last key the table has no entry for, shown beside the corner's block so a handset's own code can be named.
    private int unknown;
    private boolean strange;
    // What the phone says its keyboard is, asked once: null where it does not say.
    private static String keyboard;
    private static boolean asked;

    /** The block in the corner while keys are the pane's, and the code of a key with no name. MIDP 2.0 build only. */
    private void corner(Graphics g) {
        if (typing() && !aside()) {
            // Keys are the pane's: a block in the corner, on every theme and with the overlay up or not.
            g.setColor(theme.ink);
            g.fillRect(0, 0, 4, 9);
            g.setColor(theme.bg);
            g.drawRect(0, 0, 4, 9);
            if (strange) {
                // A key the table has no name for, by its code, until a key that has one: so a handset's
                // own code can be read off the screen and named.
                String code = "key " + unknown;
                g.fillRect(5, 0, font.stringWidth(code) + 2, font.getHeight());
                g.setColor(theme.ink);
                g.drawString(code, 6, 0, Graphics.TOP | Graphics.LEFT);
            }
        }
    }
}
