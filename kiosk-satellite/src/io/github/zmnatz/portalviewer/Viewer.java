package io.github.zmnatz.portalviewer;

import android.annotation.SuppressLint;
import android.content.Context;
import android.net.Uri;
import android.util.DisplayMetrics;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

/**
 * Portal's viewer in a WebView that outlives the overlays it is shown in.
 *
 * <p>Portal only sends to a screen that is connected. So while nothing shows, the WebView stays loaded
 * without a parent: to the page that is a hidden tab, which keeps its connection.
 */
final class Viewer {
    interface Reader {
        void onState(Visibility.State state);
    }

    /** Polls without a viewer, or without an answer, before it is loaded again. */
    private static final int RETRY_POLLS = 20;

    private final Context context;
    private final String script;
    private WebView web;
    private FrameLayout parent;
    private String address;
    private int failures;

    Viewer(Context context, String script) {
        this.context = context;
        this.script = script;
    }

    String address() {
        return address;
    }

    /** Open an address, unless it is open already. */
    void load(String address) {
        if (address == null ? this.address == null : address.equals(this.address)) return;
        this.address = address;
        reload();
    }

    private void reload() {
        failures = 0;
        release();
        if (address == null) return;
        web = build();
        if (parent != null) parent.addView(web);
        web.loadUrl(address);
    }

    @SuppressLint("SetJavaScriptEnabled")
    private WebView build() {
        WebView view = new WebView(context);
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        // For announcements. Nobody taps a page that is not on screen.
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        String host = Uri.parse(address).getHost();
        view.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                // The viewer stays where it is, whatever a page links to.
                return request.isForMainFrame() && !String.valueOf(host).equalsIgnoreCase(request.getUrl().getHost());
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                // The cookie is this kiosk's approval.
                CookieManager.getInstance().flush();
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                // Without this, Android ends Kiosk Satellite too.
                if (view == web) reload();
                return true;
            }
        });
        // Portal tells pages the size of the screen, also before it was on it.
        DisplayMetrics screen = context.getResources().getDisplayMetrics();
        view.measure(
            View.MeasureSpec.makeMeasureSpec(screen.widthPixels, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(screen.heightPixels, View.MeasureSpec.EXACTLY));
        view.layout(0, 0, screen.widthPixels, screen.heightPixels);
        return view;
    }

    /** Ask what the viewer shows. Without an answer, or a viewer, it is loaded again after a while. */
    void read(Reader reader) {
        if (web == null) {
            reader.onState(Visibility.State.parse(null));
            return;
        }
        if (++failures > RETRY_POLLS) {
            reload();
            return;
        }
        WebView asked = web;
        asked.evaluateJavascript(script, answer -> {
            if (asked != web) return;
            Visibility.State state = Visibility.State.parse(answer);
            if (!state.is("other")) failures = 0;
            reader.onState(state);
        });
    }

    View attach(Context overlay) {
        FrameLayout frame = new FrameLayout(overlay);
        take();
        parent = frame;
        if (web != null) frame.addView(web);
        return frame;
    }

    /** An overlay went away. Another one may have the viewer by now. */
    void detach(View frame) {
        if (frame != parent) return;
        take();
        parent = null;
    }

    private void take() {
        if (web != null && web.getParent() != null) ((ViewGroup) web.getParent()).removeView(web);
    }

    private void release() {
        if (web == null) return;
        take();
        web.destroy();
        web = null;
    }

    void destroy() {
        address = null;
        release();
        parent = null;
    }
}
