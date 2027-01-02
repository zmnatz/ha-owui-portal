package io.github.zmnatz.portalviewer;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.util.Collections;
import java.util.Map;
import me.jxl.kiosk.plugins.KioskPlugin;
import me.jxl.kiosk.plugins.KsTheme;
import me.jxl.kiosk.plugins.OverlayFactory;
import me.jxl.kiosk.plugins.OverlaySpec;
import me.jxl.kiosk.plugins.PluginHost;

/**
 * Keeps Portal's own viewer loaded, and puts it over the dashboard while it has something to show.
 *
 * <p>Kiosk Satellite calls plugins on a worker. Everything here happens on the main thread instead,
 * where a WebView has to be.
 */
public final class PortalViewerPlugin implements KioskPlugin {
    private static final String OVERLAY = "viewer";
    private static final long POLL_MS = 1000;
    /** Shorter than the shortest screensaver delay. */
    private static final int STAY_ON_POLLS = 20;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable poll = this::poll;
    private final Visibility visibility = new Visibility();

    private volatile boolean alive;
    private PluginHost host;
    private Viewer viewer;
    private String homeAssistant;
    private String address = "";
    private boolean popups = true;
    private boolean stayOn = true;
    private boolean showing;
    private int polls;
    private String status;

    @Override
    public void start(PluginHost host, Map<String, Object> settings) throws IOException {
        this.host = host;
        String script = read(host.openAsset("state.js"));
        Context context = host.applicationContext();
        alive = true;
        host.subscribe("browser.state");
        onMain(() -> {
            viewer = new Viewer(context, script);
            apply(settings);
            poll();
        });
        readHomeAssistant();
    }

    @Override
    public void configure(Map<String, Object> settings) {
        onMain(() -> apply(settings));
    }

    @Override
    public void execute(String command, Map<String, Object> arguments) {
        onMain(() -> {
            if (command.equals("show")) visibility.force();
            else visibility.dismiss();
            follow();
        });
    }

    @Override
    public void onEvent(String event, Map<String, Object> payload) {
        if (event.equals("ks.browser.state")) {
            readHomeAssistant();
        } else if (event.equals("overlay.closed") && OVERLAY.equals(payload.get("key"))) {
            onMain(() -> {
                // Kiosk Satellite took it down already.
                showing = false;
                visibility.dismiss();
            });
        }
    }

    @Override
    public void stop() {
        alive = false;
        main.removeCallbacks(poll);
        main.post(() -> {
            if (viewer != null) viewer.destroy();
            viewer = null;
        });
    }

    /** Run something for as long as the plugin does. The host refuses calls after that. */
    private void onMain(Runnable action) {
        main.post(() -> {
            if (!alive) return;
            try {
                action.run();
            } catch (IllegalStateException error) {
                // It stopped in the meantime. Anything else is a mistake here.
                if (alive) throw error;
            }
        });
    }

    private void apply(Map<String, Object> settings) {
        address = String.valueOf(settings.get("address")).trim();
        popups = Boolean.TRUE.equals(settings.get("popups"));
        stayOn = Boolean.TRUE.equals(settings.get("stayOn"));
        load();
    }

    private void readHomeAssistant() {
        host.executeCommand("getDashboardState", Collections.emptyMap(), (ok, data, error) -> {
            Object url = ok ? ((Map<?, ?>) data).get("homeAssistantUrl") : null;
            if (url == null) return;
            onMain(() -> {
                homeAssistant = url.toString().replaceAll("/+$", "");
                load();
            });
        });
    }

    private void load() {
        if (address.isEmpty()) {
            if (homeAssistant != null) viewer.load(homeAssistant + "/portal");
        } else if (isWeb(address)) {
            viewer.load(address);
        } else {
            viewer.load(null);
        }
    }

    private static boolean isWeb(String address) {
        try {
            URI uri = URI.create(address);
            return uri.getHost() != null
                && ("http".equalsIgnoreCase(uri.getScheme()) || "https".equalsIgnoreCase(uri.getScheme()));
        } catch (IllegalArgumentException error) {
            return false;
        }
    }

    private void poll() {
        main.removeCallbacks(poll);
        if (!alive) return;
        main.postDelayed(poll, POLL_MS);
        viewer.read(state -> onMain(() -> {
            visibility.update(state, popups);
            follow();
            report(state);
        }));
        if (showing && stayOn && ++polls % STAY_ON_POLLS == 0) control("postponeScreensaver");
    }

    /** Make the screen match what was decided. */
    private void follow() {
        boolean wake = visibility.takeWake();
        if (visibility.visible() != showing) {
            showing = !showing;
            if (showing) host.showOverlay(OVERLAY, spec(), new ViewerOverlay());
            else host.hideOverlay(OVERLAY);
        }
        if (showing && wake) control("stopScreensaver");
    }

    private static OverlaySpec spec() {
        // Over the calendar and the like, and under the screensaver, which is dismissed for it.
        return OverlaySpec.fullScreen().layer(OverlaySpec.LAYER_VIEWS)
            .enter(OverlaySpec.FADE).exit(OverlaySpec.FADE);
    }

    private void control(String command) {
        host.executeCommand(command, Collections.emptyMap(), (ok, data, error) -> {
            if (!ok && alive) host.log(command + ": " + error);
        });
    }

    private void report(Visibility.State state) {
        String text;
        boolean problem = false;
        if (viewer.address() == null) {
            text = address.isEmpty()
                ? "Waiting for this kiosk's Home Assistant address"
                : "The Portal address must start with http:// or https://";
            problem = !address.isEmpty();
        } else if (state.is("page")) {
            text = showing ? "Showing a page" : "Connected. The page was closed on this kiosk";
        } else if (state.is("empty")) {
            text = "Connected. Nothing to show";
        } else if (state.is("code")) {
            text = "Waiting for approval in Home Assistant";
        } else if (state.is("connecting")) {
            text = "Connecting to " + viewer.address();
        } else {
            text = "No Portal at " + viewer.address() + ". Trying again";
            problem = true;
        }
        if (text.equals(status)) return;
        status = text;
        host.status(text, problem);
    }

    private static String read(InputStream stream) throws IOException {
        try (InputStream in = stream) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[4096];
            for (int count; (count = in.read(buffer)) > 0; ) out.write(buffer, 0, count);
            return out.toString("UTF-8");
        }
    }

    /** Lends the one viewer to whichever overlay Kiosk Satellite builds. */
    private final class ViewerOverlay implements OverlayFactory {
        @Override
        public View create(Context context, KsTheme theme) {
            // The plugin can stop while Kiosk Satellite builds this.
            return viewer == null ? new View(context) : viewer.attach(context);
        }

        @Override
        public void onDestroy(View view) {
            if (viewer != null) viewer.detach(view);
        }
    }
}
