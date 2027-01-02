package io.github.zmnatz.portalviewer;

import android.content.Context;
import android.view.MotionEvent;
import android.widget.FrameLayout;

/**
 * Holds the viewer while it shows, and closes it on a swipe in from the top, left or right edge.
 *
 * <p>An overlay takes every touch, so Kiosk Satellite's own gestures do not work over it.
 */
final class ViewerFrame extends FrameLayout {
    private static final int EDGE_DP = 32;
    private static final int SWIPE_DP = 80;

    private final float density;
    private Runnable onTouch = () -> {};
    private Runnable onSwipe = () -> {};
    private float startX;
    private float startY;
    private boolean swiped;

    ViewerFrame(Context context) {
        super(context);
        density = context.getResources().getDisplayMetrics().density;
    }

    void listen(Runnable onTouch, Runnable onSwipe) {
        this.onTouch = onTouch;
        this.onSwipe = onSwipe;
    }

    /** Not onInterceptTouchEvent, which a page that scrolls can turn off. */
    @Override
    public boolean dispatchTouchEvent(MotionEvent event) {
        if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
            startX = event.getX();
            startY = event.getY();
            swiped = false;
            onTouch.run();
        } else if (!swiped && closes(event.getX(), event.getY())) {
            swiped = true;
            onSwipe.run();
        }
        super.dispatchTouchEvent(event);
        // Or the rest of a touch that no view took would not come.
        return true;
    }

    private boolean closes(float x, float y) {
        float edge = EDGE_DP * density;
        float across = x - startX;
        float down = y - startY;
        float far = SWIPE_DP * density;
        boolean sideways = Math.abs(across) > Math.abs(down);
        return (startX < edge && across > far && sideways)
            || (startX > getWidth() - edge && -across > far && sideways)
            || (startY < edge && down > far && !sideways);
    }
}
