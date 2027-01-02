package io.github.zmnatz.portalviewer;

/** Decides when the viewer is on screen. It knows nothing about Android, so that it can be tested. */
final class Visibility {
    /** Polls, of a second each. Portal looks empty for a moment after it reconnects. */
    static final int EMPTY_POLLS = 2;
    /** How long a page stays up while the connection is away. */
    static final int AWAY_POLLS = 15;

    /** What assets/state.js returns. */
    static final class State {
        final String kind;
        final String connection;
        final String element;
        final String hash;
        final int popups;

        State(String kind, String connection, String element, String hash, int popups) {
            this.kind = kind;
            this.connection = connection;
            this.element = element;
            this.hash = hash;
            this.popups = popups;
        }

        /** Read the answer of evaluateJavascript, which is null for a page that is not there. */
        static State parse(String json) {
            String text = json == null ? "" : json.replace("\"", "");
            String[] parts = text.split("\\|", -1);
            if (parts.length != 5) return new State("other", "", "", "", 0);
            try {
                return new State(parts[0], parts[1], parts[2], parts[3], Integer.parseInt(parts[4]));
            } catch (NumberFormatException error) {
                return new State("other", "", "", "", 0);
            }
        }

        boolean is(String kind) {
            return this.kind.equals(kind);
        }

        /** Whether this is the other page, loaded again because the viewer reconnected. */
        boolean restores(State other) {
            return other != null && hash.equals(other.hash) && !connection.equals(other.connection);
        }
    }

    private State last = new State("other", "", "", "", 0);
    private State shown;
    private State dismissed;
    private boolean dismissedCode;
    private boolean dismissedPopups;
    private boolean visible;
    private boolean wake;
    private int polls;

    /** Whether the viewer should be on screen. */
    boolean visible() {
        return visible;
    }

    /** Whether something new came up since the last call, for which the screen should wake. */
    boolean takeWake() {
        boolean result = wake;
        wake = false;
        return result;
    }

    void update(State state, boolean showPopups) {
        polls = state.kind.equals(last.kind) ? polls + 1 : 1;
        int popupsBefore = last.popups;
        last = state;
        if (state.popups == 0) dismissedPopups = false;
        boolean popup = showPopups && state.popups > 0 && !dismissedPopups;
        if (popup && state.popups > popupsBefore) wake = true;

        boolean wanted;
        if (state.is("page")) {
            dismissedCode = false;
            wanted = wantsPage(state);
        } else if (state.is("code")) {
            wanted = !dismissedCode;
            if (wanted && !visible) wake = true;
        } else if (state.is("empty")) {
            dismissedCode = false;
            boolean cleared = shown == null || state.connection.equals(shown.connection);
            wanted = visible && !cleared && polls < EMPTY_POLLS;
            if (cleared || polls >= EMPTY_POLLS) {
                shown = null;
                dismissed = null;
            }
        } else {
            wanted = visible && polls < AWAY_POLLS;
        }
        visible = wanted || popup;
    }

    private boolean wantsPage(State page) {
        if (dismissed != null) {
            if (page.element.equals(dismissed.element) || page.restores(dismissed)) {
                // From here on, the same page in this connection is one that was sent again.
                dismissed = page;
                return false;
            }
            dismissed = null;
            shown = null;
        }
        if (shown == null || !page.element.equals(shown.element)) {
            if (!page.restores(shown)) wake = true;
            shown = page;
        }
        return true;
    }

    /** Someone closed the viewer. What it shows now stays away until something else is sent. */
    void dismiss() {
        visible = false;
        wake = false;
        dismissed = last.is("page") ? last : null;
        dismissedCode = last.is("code");
        dismissedPopups = last.popups > 0;
    }

    /** Someone asked for what they closed. It comes up with the next update. */
    void restore() {
        shown = null;
        dismissed = null;
        dismissedCode = false;
        dismissedPopups = false;
    }
}
