package muxway;

/**
 * The command row of the other clients, as a list: Claude Code's slash
 * commands and a shell's starters, the strings the web's commands.ts
 * has. A pick is sent with Enter. MIDP 2.0 build only: Ui.COMMANDS is
 * false in the 1.0 build and ProGuard drops this class.
 */
final class Commands {
    static final String[] CLAUDE = {
        "/clear", "/exit", "/compact", "/rename", "/model", "/resume", "/usage", "/context", "/help", "/status",
        "/cost", "/todos", "/plan", "/review", "/memory", "/init", "/config", "/permissions", "/mcp", "/agents",
        "/hooks", "/doctor", "/fast", "/export",
    };

    static final String[] SHELL = {
        "exit", "htop", "claude", "claude -c", "claude --resume", "codex", "agy", "gemini", "git status", "git diff",
        "git log --oneline -20", "git pull", "git push", "git stash", "git stash pop", "make", "make test", "npm test",
        "npm run build", "docker ps", "tmux ls", "ls", "ls -la", "pwd", "cd ..", "clear", "history", "df -h", "free -h",
    };

    private static final String[] SHELLS = {"bash", "zsh", "fish", "sh", "dash", "ash", "ksh", "tcsh", "csh"};

    /** The AI CLIs a split may begin a pane with, by the protocol's word and the name the list gives. */
    private static final String[][] STARTERS = {
        {"claude", "Claude"}, {"codex", "Codex"}, {"agy", "Antigravity"}, {"gemini", "Gemini"}, {"copilot", "Copilot"},
        {"opencode", "OpenCode"},
    };

    /** The name of a starter's word; null for a word that is not one of the six. */
    static String starterName(String word) {
        for (int i = 0; i < STARTERS.length; i++) {
            if (STARTERS[i][0].equals(word)) {
                return STARTERS[i][1];
            }
        }
        return null;
    }

    /**
     * The installed starters a host's flags column names after start=,
     * in the host's order: each once, only words of the fixed six, at
     * most six. Empty without the flag or with start= alone.
     */
    static String[] starters(String flags) {
        String[] words = Text.split(flags, '|');
        java.util.Vector found = new java.util.Vector();
        for (int i = 0; i < words.length; i++) {
            String w = words[i].trim();
            if (!w.startsWith("start=")) {
                continue;
            }
            String[] named = Text.split(w.substring(6), ',');
            for (int j = 0; j < named.length; j++) {
                String s = named[j].trim();
                if (starterName(s) != null && found.indexOf(s) < 0) {
                    found.addElement(s);
                }
            }
        }
        String[] out = new String[found.size()];
        found.copyInto(out);
        return out;
    }

    private Commands() {
    }

    /** The list for the program in the pane, or the lens it is viewed with; null when it has none. */
    static String[] of(String command, boolean claudeLens) {
        if (command.equals("claude") || claudeLens) {
            return CLAUDE;
        }
        for (int i = 0; i < SHELLS.length; i++) {
            if (command.equals(SHELLS[i])) {
                return SHELL;
            }
        }
        return null;
    }
}
