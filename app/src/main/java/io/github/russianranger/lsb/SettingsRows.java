package io.github.russianranger.lsb;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.Switch;
import android.widget.TextView;
import java.util.function.Consumer;
import java.util.function.IntConsumer;

/** Native editors shared by the launcher settings categories. */
final class SettingsRows {
    private static final int PRIMARY = 0xffeaf0ef, MUTED = 0xffb1c3cf, ACCENT = 0xff92e0dc;
    private SettingsRows() {}

    private static int dp(Context context, int value) {
        return Math.round(value * context.getResources().getDisplayMetrics().density);
    }

    private static void style(TextView view, int size, int color) {
        view.setTypeface(Typeface.create("sans-serif", Typeface.NORMAL));
        view.setTextColor(color);
        view.setTextSize(size);
    }

    static TextView label(LinearLayout parent, String text) {
        TextView label = new TextView(parent.getContext());
        style(label, 16, PRIMARY);
        label.setText(text);
        label.setPadding(0, dp(parent.getContext(), 8), 0, 0);
        parent.addView(label);
        return label;
    }

    static void section(LinearLayout parent, String title) {
        TextView heading = label(parent, title);
        style(heading, 15, ACCENT);
        heading.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        heading.setPadding(0, dp(parent.getContext(), 16), 0, dp(parent.getContext(), 2));
        if (android.os.Build.VERSION.SDK_INT >= 28) heading.setAccessibilityHeading(true);
    }

    static void hint(LinearLayout parent, String text) {
        if (text == null || text.isEmpty()) return;
        TextView help = label(parent, text);
        style(help, 14, MUTED);
        help.setPadding(0, 0, 0, dp(parent.getContext(), 8));
    }

    static Switch toggle(LinearLayout parent, String id, String title, String hint,
                         boolean value, boolean enabled, Consumer<Boolean> changed) {
        Context context = parent.getContext();
        Switch control = new Switch(context);
        style(control, 16, PRIMARY);
        control.setText(title);
        control.setTag(id);
        control.setSwitchPadding(dp(context, 12));
        control.setMinHeight(dp(context, 48));
        control.setChecked(value);
        control.setEnabled(enabled);
        control.setAlpha(enabled ? 1f : 0.65f);
        control.setOnCheckedChangeListener((button, checked) -> {
            changed.accept(checked);
            LauncherSettings.refreshSummaries(parent);
        });
        parent.addView(control);
        hint(parent, hint);
        return control;
    }

    static Spinner choice(LinearLayout parent, String id, String title, String hint, String[] labels,
                          int index, boolean enabled, IntConsumer changed) {
        Context context = parent.getContext();
        TextView caption = label(parent, title);
        Spinner control = new Spinner(context);
        control.setId(View.generateViewId());
        caption.setLabelFor(control.getId());
        control.setTag(id);
        control.setContentDescription(title);
        control.setMinimumHeight(dp(context, 48));
        control.setAdapter(new ArrayAdapter<>(context, android.R.layout.simple_spinner_dropdown_item, labels));
        int selected = Math.max(0, Math.min(index, labels.length - 1));
        control.setSelection(selected, false);
        control.setEnabled(enabled);
        control.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            private int previous = selected;
            @Override public void onNothingSelected(AdapterView<?> unused) {}
            @Override public void onItemSelected(AdapterView<?> unused, View view, int position, long rowId) {
                // Android also sends this event while attaching a spinner. Viewing settings must be read-only.
                if (position == previous) return;
                previous = position;
                changed.accept(position);
                LauncherSettings.refreshSummaries(parent);
            }
        });
        parent.addView(control);
        hint(parent, hint);
        return control;
    }

    static Button action(LinearLayout parent, String id, String title, boolean enabled, Runnable click) {
        Button button = new Button(parent.getContext());
        style(button, 15, PRIMARY);
        button.setAllCaps(false);
        button.setText(title);
        button.setTag(id);
        button.setEnabled(enabled);
        button.setBackgroundTintList(ColorStateList.valueOf(0xff304b5b));
        button.setOnClickListener(view -> {
            click.run();
            LauncherSettings.refreshSummaries(parent);
        });
        parent.addView(button);
        return button;
    }
}
