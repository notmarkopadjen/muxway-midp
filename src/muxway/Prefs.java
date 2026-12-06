package muxway;

import javax.microedition.rms.RecordStore;

/** Settings, kept in the phone's record store. */
final class Prefs {
    private static final String STORE = "muxway";
    // Panes remembered with a view of their own; the oldest goes first.
    static final int PANES = 32;

    String server = "";
    String token = "";
    int width;
    int refresh;
    // How the hub spells what the phone cannot show: 0 Unicode, 1 Latin-1, 2 ASCII.
    int text = Ui.TEXT;
    // A stamp of the install file's token last taken, so a new install file is taken once.
    String installed = "";
    // The pane canvas's colours: 0 amber, 1 green, 2 paper; MIDP 2.0 build only.
    int theme;
    // Brief answers turned off: without it a text to an AI CLI asks for a short answer, where the host
    // takes the wish. Kept as the off switch so a record from before the setting reads as on. MIDP 2.0 build only.
    boolean noBrief;

    private String[] paneAddress = new String[0];
    private int[] paneView = new int[0];

    boolean ready() {
        return server.length() > 0 && token.length() > 0;
    }

    /** The view of a pane: 0 auto, 1 plain, 2 and up a lens by its number. */
    int view(String address) {
        for (int i = 0; i < paneAddress.length; i++) {
            if (paneAddress[i].equals(address)) {
                return paneView[i];
            }
        }
        return 0;
    }

    void setView(String address, int view) {
        for (int i = 0; i < paneAddress.length; i++) {
            if (paneAddress[i].equals(address)) {
                paneView[i] = view;
                return;
            }
        }
        int n = paneAddress.length, drop = n == PANES ? 1 : 0;
        String[] a = new String[n - drop + 1];
        int[] v = new int[a.length];
        System.arraycopy(paneAddress, drop, a, 0, n - drop);
        System.arraycopy(paneView, drop, v, 0, n - drop);
        a[a.length - 1] = address;
        v[v.length - 1] = view;
        paneAddress = a;
        paneView = v;
    }

    /** Fills the fields from one record; a short or old one leaves the newer fields at their defaults. */
    void read(String record) {
        String[] f = Text.split(record, '\n');
        int version = Text.toInt(f[0], 0);
        if (f.length < 5 || version < 1 || version > 5) {
            return;
        }
        server = f[1];
        token = f[2];
        width = Text.toInt(f[3], width);
        refresh = Text.toInt(f[4], 0);
        if (version < 2) {
            return;
        }
        text = f.length > 5 ? Math.max(0, Math.min(2, Text.toInt(f[5], Ui.TEXT))) : Ui.TEXT;
        installed = version >= 3 && f.length > 6 ? f[6] : "";
        if (Ui.THEME) {
            theme = version >= 4 && f.length > 7 ? Math.max(0, Math.min(2, Text.toInt(f[7], 0))) : 0;
        }
        if (Ui.BRIEF) {
            // On unless a record of this version says off: a record from before the setting has none.
            noBrief = version >= 5 && f.length > 8 && f[8].equals("0");
        }
        paneAddress = new String[0];
        paneView = new int[0];
        for (int i = Ui.BRIEF && version >= 5 ? 9 : version >= 4 ? 8 : version >= 3 ? 7 : 6; i < f.length; i++) {
            String[] p = Text.split(f[i], '\t');
            if (p.length == 2 && p[0].length() > 0) {
                setView(p[0], Math.max(0, Text.toInt(p[1], 0)));
            }
        }
    }

    String record() {
        // The 2.0 build writes version 5 with the theme and brief answers; the 1.0 build has neither and keeps writing 3.
        StringBuffer s = new StringBuffer(Ui.THEME ? "5\n" : "3\n");
        s.append(server).append('\n').append(token).append('\n').append(width).append('\n');
        s.append(refresh).append('\n').append(text).append('\n').append(installed);
        if (Ui.THEME) {
            s.append('\n').append(theme).append('\n').append(noBrief ? 0 : 1);
        }
        for (int i = 0; i < paneAddress.length; i++) {
            s.append('\n').append(paneAddress[i]).append('\t').append(paneView[i]);
        }
        return s.toString();
    }

    void load() {
        try {
            RecordStore rs = RecordStore.openRecordStore(STORE, true);
            try {
                if (rs.getNumRecords() > 0) {
                    read(new String(rs.getRecord(1), "UTF-8"));
                }
            } finally {
                rs.closeRecordStore();
            }
        } catch (Exception e) {
        }
    }

    void save() {
        try {
            RecordStore rs = RecordStore.openRecordStore(STORE, true);
            try {
                byte[] raw = record().getBytes("UTF-8");
                if (rs.getNumRecords() > 0) {
                    rs.setRecord(1, raw, 0, raw.length);
                } else {
                    rs.addRecord(raw, 0, raw.length);
                }
            } finally {
                rs.closeRecordStore();
            }
        } catch (Exception e) {
        }
    }
}
