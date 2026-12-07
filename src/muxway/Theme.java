package muxway;

/**
 * The pane canvas's colours, the guideline's tokens: amber, green, paper, blue.
 * MIDP 2.0 build only: the 1.0 build's screen is monochrome, Ui.THEME is
 * false there and ProGuard drops this class.
 */
final class Theme {
    static final String[] NAMES = {"Amber", "Green", "Paper", "Blue"};
    private static final int[] BACKGROUND = {0x0a0603, 0x050806, 0xf1ead8, 0x123a8c};
    private static final int[] INK = {0xffb000, 0x39ff14, 0x1f2a1f, 0xe6eeff};

    // A directory's colour by the table's index (the core's guideline, section 1.5): one set for the two
    // dark themes and blue, the dark set of the same hues for paper.
    private static final int[] HUE_DARK = {
        0xffc247, 0xe8e24a, 0x9ee04a, 0x4ad07a, 0x3fd6b0, 0x3ad6ff, 0x4aa8ff, 0x7a8cff, 0xb07aff, 0xe36bd8, 0xff7ab0, 0xc8a06a,
    };
    private static final int[] HUE_PAPER = {
        0x8a6b00, 0x6f6a00, 0x4e7a12, 0x0b5d2a, 0x0a5f55, 0x0b5f73, 0x0b4f8a, 0x33408f, 0x5b2d8a, 0x8a2a7a, 0x9a2a55, 0x6b4f1f,
    };

    /** The colours a directory may have, by name, in the order of the table (the core's guideline, section 1.5). */
    static final String[] HUES = {
        "gold", "lemon", "lime", "green", "mint", "cyan", "azure", "blue", "violet", "magenta", "pink", "tan",
    };

    /**
     * The colour column of a listing as the table's index, 0 to 11; -1 for
     * none, an empty column and anything that is not one of the twelve
     * names. The hub says the colour, the owner's pin applied; the phone
     * never works it out.
     */
    static int index(String column) {
        for (int i = 0; i < HUES.length; i++) {
            if (HUES[i].equals(column)) {
                return i;
            }
        }
        return -1;
    }

    final int bg;
    final int ink;
    private final boolean paper;

    Theme(int which) {
        bg = BACKGROUND[which];
        ink = INK[which];
        paper = which == 2;
    }

    /** The colour of the table's entry on this theme's ground. */
    int hue(int index) {
        return hue(index, paper);
    }

    /** The colour of the table's entry on a light ground or a dark one. */
    static int hue(int index, boolean light) {
        return (light ? HUE_PAPER : HUE_DARK)[index];
    }
}
