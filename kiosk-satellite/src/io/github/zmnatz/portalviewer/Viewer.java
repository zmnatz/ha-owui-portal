package io.github.zmnatz.portalviewer;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Color;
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
 * <p>Portal only sends to a screen that is connected and answers. Without a window, a WebView stops
 * answering after some minutes. So while nothing shows, it is in an overlay of one dot.
 */
final class Viewer {
    interface Reader {
        void onState(Visibility.State state);
    }

    /** Polls without a viewer, or without an answer, before it is loaded again. */
    private static final int RETRY_POLLS = 20;
    private static final int FILL = ViewGroup.LayoutParams.MATCH_PARENT;

    private final Context context;
    private final String script;
    private WebView web;
    private ViewerFrame parent;
    private FrameLayout keeper;
    private int width;
    private int height;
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
        place();
        web.loadUrl(address);
    }

    @SuppressLint("SetJavaScriptEnabled")
    private WebView build() {
        WebView view = new Page(context);
        // See the style in assets/state.js.
        view.setBackgroundColor(Color.TRANSPARENT);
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
        width = screen.widthPixels;
        height = screen.heightPixels;
        view.measure(
            View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY));
        view.layout(0, 0, width, height);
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

    /** Make the place where the viewer is while nothing shows. */
    FrameLayout keep(Context overlay) {
        keeper = new FrameLayout(overlay);
        // Enough to be drawn, and not to be seen.
        keeper.setAlpha(0.01f);
        place();
        return keeper;
    }

    ViewerFrame attach(Context overlay) {
        parent = new ViewerFrame(overlay);
        place();
        return parent;
    }

    /** An overlay went away. Another one may have the viewer by now. */
    void detach(View frame) {
        if (frame == parent) {
            parent = null;
            // Android's size of the screen can leave out its bars, which the overlay covers.
            if (frame.getWidth() > 0 && frame.getHeight() > 0) {
                width = frame.getWidth();
                height = frame.getHeight();
            }
        } else if (frame == keeper) {
            keeper = null;
        } else {
            return;
        }
        place();
    }

    /** Put the viewer where it belongs now. */
    private void place() {
        if (web == null) return;
        FrameLayout place = parent != null ? parent : keeper;
        if (place != null && web.getParent() == place) return;
        take();
        // It keeps its size in the keeper, which is a dot. In the overlay it is under the close button.
        if (place == keeper && place != null) place.addView(web, new FrameLayout.LayoutParams(width, height));
        else if (place != null) place.addView(web, 0, new FrameLayout.LayoutParams(FILL, FILL));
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
        keeper = null;
    }

    /**
     * A WebView that Kiosk Satellite does not take for its dashboard.
     *
     * <p>While something covers the dashboard, Kiosk Satellite hides every WebView in its window with a
     * page of Home Assistant's address. The viewer has one too, and would cover the screen unseen.
     */
    private static final class Page extends WebView {
        Page(Context context) {
            super(context);
        }

        @Override
        public String getUrl() {
            return null;
        }
    }
}
