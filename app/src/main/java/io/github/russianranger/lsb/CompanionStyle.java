package io.github.russianranger.lsb;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.view.Gravity;
import android.widget.Button;
import android.widget.TextView;

/** The lower panel always draws an opaque, dark FFXI-style menu. */
final class CompanionStyle {
    static final int BG = 0xff050b1e, PANEL = 0xff101f49, INK = 0xff060f2f;
    static final int TEXT = 0xfff0f4ff, MUTED = 0xffb6c7ed, BLUE = 0xff98dcff;
    static final int GOLD = 0xffffdf96, ALERT = 0xffffaaa7;
    private CompanionStyle() { }

    static int dp(Context context, int size) {
        return Math.round(size * context.getResources().getDisplayMetrics().density);
    }

    static Drawable tile(Context context, boolean selected) {
        // Only the main screen gives these panels a controller focus.
        StateListDrawable panel = new StateListDrawable();
        panel.addState(new int[]{android.R.attr.state_focused}, face(context, selected, true));
        panel.addState(new int[]{}, face(context, selected, false));
        return new RippleDrawable(ColorStateList.valueOf(0x5275b7fc), panel, null);
    }

    private static Drawable face(Context context, boolean selected, boolean focused) {
        int[] colors = selected ? new int[]{0xff345996, 0xff213f79, 0xff142e60}
            : new int[]{0xff1c346b, 0xff122656, 0xff0c193f};
        GradientDrawable face = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, colors);
        face.setCornerRadius(dp(context, 7));
        face.setStroke(Math.max(1, dp(context, focused ? 3 : 1)), focused ? BLUE : selected ? GOLD : 0xff536fa4);
        return face;
    }

    static TextView text(Context context, String value, int size, int color) {
        TextView view = new TextView(context);
        view.setText(value);
        view.setTextColor(color);
        view.setTextSize(size);
        view.setIncludeFontPadding(false);
        view.setShadowLayer(2, 0, 1, BG);
        return view;
    }

    static TextView title(Context context, String value) {
        TextView view = text(context, value, 19, GOLD);
        view.setTypeface(Typeface.SERIF, Typeface.BOLD);
        view.setPadding(dp(context, 4), dp(context, 4), dp(context, 4), dp(context, 5));
        return view;
    }

    static Button button(Context context, String label, Runnable action) {
        Button button = new Button(context);
        button.setAllCaps(false);
        button.setText(label);
        button.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        button.setTextSize(15);
        button.setIncludeFontPadding(false);
        button.setGravity(Gravity.CENTER);
        button.setMinWidth(0);
        button.setMinimumWidth(0);
        button.setMinHeight(dp(context, 48));
        button.setPadding(dp(context, 6), dp(context, 5), dp(context, 6), dp(context, 5));
        button.setStateListAnimator(null);
        button.setBackgroundTintList(null);
        button.setBackground(tile(context, false));
        button.setTextColor(new ColorStateList(new int[][]{{-android.R.attr.state_enabled}, {}},
            new int[]{0xff8695b4, TEXT}));
        button.setOnClickListener(v -> action.run());
        return button;
    }
}
