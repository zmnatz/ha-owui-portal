package io.github.zmnatz.portalviewer;

/** Run by build.sh. */
public final class VisibilityTest {
    private static Visibility.State page(String connection, String element, String hash) {
        return new Visibility.State("page", connection, element, hash, 0);
    }

    private static Visibility.State kind(String kind) {
        return new Visibility.State(kind, "a", "", "", 0);
    }

    private static Visibility.State popups(int count) {
        return new Visibility.State("empty", "a", "", "", count);
    }

    private static void expect(Visibility screen, boolean visible, boolean wake, String what) {
        if (screen.visible() != visible) throw new AssertionError(what + ": visible is " + !visible);
        if (screen.takeWake() != wake) throw new AssertionError(what + ": wake is " + !wake);
    }

    public static void main(String[] args) {
        pagesComeAndGo();
        closedPagesStayAway();
        reconnecting();
        pairing();
        popUps();
        onRequest();
        answers();
        System.out.println("VisibilityTest passed");
    }

    private static void pagesComeAndGo() {
        Visibility screen = new Visibility();
        screen.update(kind("empty"), true);
        expect(screen, false, false, "empty");
        screen.update(page("a", "1", "x"), true);
        expect(screen, true, true, "a page");
        screen.update(page("a", "1", "x"), true);
        expect(screen, true, false, "still that page");
        screen.update(page("a", "2", "y"), true);
        expect(screen, true, true, "another page");
        screen.update(kind("empty"), true);
        expect(screen, false, false, "cleared");
        screen.update(page("a", "3", "y"), true);
        expect(screen, true, true, "the same page after clearing");
        screen.update(page("b", "4", "y"), true);
        screen.update(page("c", "5", "y"), true);
        screen.update(kind("empty"), true);
        expect(screen, true, false, "empty for a moment after reconnecting");
        screen.update(kind("empty"), true);
        expect(screen, false, false, "still empty");
    }

    private static void closedPagesStayAway() {
        Visibility screen = new Visibility();
        screen.update(page("a", "1", "x"), true);
        screen.dismiss();
        screen.update(page("a", "1", "x"), true);
        expect(screen, false, false, "closed");
        screen.update(page("b", "2", "x"), true);
        expect(screen, false, false, "closed, and the viewer reconnected");
        screen.update(page("b", "3", "x"), true);
        expect(screen, true, true, "sent again");
        screen.dismiss();
        screen.update(page("b", "4", "y"), true);
        expect(screen, true, true, "another page after closing");
    }

    private static void reconnecting() {
        Visibility screen = new Visibility();
        screen.update(page("a", "1", "x"), true);
        screen.takeWake();
        for (int i = 1; i < Visibility.AWAY_POLLS; i++) screen.update(kind("connecting"), true);
        expect(screen, true, false, "away for a moment");
        screen.update(kind("connecting"), true);
        expect(screen, false, false, "away for long");
        screen.update(page("b", "2", "x"), true);
        expect(screen, true, false, "back, without waking anyone");
    }

    private static void pairing() {
        Visibility screen = new Visibility();
        screen.update(kind("connecting"), true);
        expect(screen, false, false, "connecting");
        screen.update(kind("code"), true);
        expect(screen, true, true, "a code to compare");
        screen.dismiss();
        screen.update(kind("code"), true);
        expect(screen, false, false, "closed the code");
    }

    private static void popUps() {
        Visibility screen = new Visibility();
        screen.update(popups(1), false);
        expect(screen, false, false, "pop-ups are off");
        screen = new Visibility();
        screen.update(popups(1), true);
        expect(screen, true, true, "a pop-up");
        screen.dismiss();
        screen.update(popups(1), true);
        expect(screen, false, false, "closed it");
        screen.update(popups(0), true);
        screen.update(popups(1), true);
        expect(screen, true, true, "the next pop-up");
    }

    private static void onRequest() {
        Visibility screen = new Visibility();
        screen.restore();
        screen.update(kind("empty"), true);
        expect(screen, false, false, "asked for nothing");
        screen.update(page("a", "1", "x"), true);
        screen.dismiss();
        screen.restore();
        screen.update(page("a", "1", "x"), true);
        expect(screen, true, true, "asked for the closed page");
    }

    private static void answers() {
        if (!Visibility.State.parse("\"page|a|1|x|2\"").is("page")) throw new AssertionError("page");
        if (Visibility.State.parse("\"page|a|1|x|2\"").popups != 2) throw new AssertionError("popups");
        for (String bad : new String[] {null, "null", "\"\"", "\"page|a|1|x|\""}) {
            if (!Visibility.State.parse(bad).is("other")) throw new AssertionError("parsed " + bad);
        }
    }
}
