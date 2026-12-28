package io.github.russianranger.lsb;

import android.content.Context;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.view.ViewTreeObserver;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.function.Consumer;
import java.util.function.Supplier;
import java.util.regex.Pattern;

/** Search and category navigation for the real launcher preference editors. */
final class LauncherSettings extends LinearLayout {
    static final class Entry {
        final String id, title, aliases;

        Entry(String id, String title, String aliases) {
            this.id = id;
            this.title = title;
            this.aliases = aliases;
        }

        boolean matches(String[] words, String category) {
            String text = normalize(title + " " + aliases + " " + category);
            String compact = text.replace(" ", "");
            for (String word : words) {
                if (!text.contains(word) && !compact.contains(word)) return false;
            }
            return true;
        }
    }

    static final class Group {
        final String id, title;
        final Supplier<String> summary;
        final List<Entry> entries;
        final Consumer<LinearLayout> editor;

        Group(String id, String title, Supplier<String> summary, List<Entry> entries,
              Consumer<LinearLayout> editor) {
            this.id = id;
            this.title = title;
            this.summary = summary;
            this.entries = entries;
            this.editor = editor;
        }
    }

    /** Transient page state only. Preferences are owned by their respective editors. */
    static final class State {
        String group = "", query = "", target = "";
        private int scrollY, cursor, revision;
        private boolean searchFocused, reveal;
        private Bundle drafts = new Bundle();

        /** Only public fields from forms with an explicit Save action belong here. */
        Bundle draft(String groupId) {
            Bundle values = drafts.getBundle(groupId);
            if (values == null) {
                values = new Bundle();
                drafts.putBundle(groupId, values);
            }
            return values;
        }

        /** Used by a contextual link, including links from outside the launcher. */
        void open(String groupId, String entryId) {
            group = groupId == null ? "" : groupId;
            query = "";
            target = entryId == null ? "" : entryId;
            scrollY = 0;
            cursor = 0;
            searchFocused = false;
            reveal = !group.isEmpty();
            revision++;
        }

        void save(Bundle out) {
            Bundle page = new Bundle();
            page.putString("group", group);
            page.putString("query", query);
            page.putString("target", target);
            page.putBoolean("reveal", reveal);
            page.putBoolean("searchFocused", searchFocused);
            page.putInt("cursor", cursor);
            page.putInt("scroll", scrollY);
            page.putBundle("drafts", drafts.deepCopy());
            out.putBundle("launcherSettings", page);
        }

        void restore(Bundle saved) {
            if (saved == null) return;
            Bundle page = saved.getBundle("launcherSettings");
            if (page == null) return;
            group = page.getString("group", "");
            query = page.getString("query", "");
            target = page.getString("target", "");
            reveal = page.getBoolean("reveal");
            searchFocused = page.getBoolean("searchFocused");
            cursor = page.getInt("cursor");
            scrollY = page.getInt("scroll");
            Bundle stored = page.getBundle("drafts");
            drafts = stored == null ? new Bundle() : stored.deepCopy();
        }
    }

    private static final Pattern WORD_BREAK = Pattern.compile("[^\\p{L}\\p{N}]+");
    private static final int TEXT = 0xffeaf0ef, MUTED = 0xffb1c3cf, TEAL = 0xff92e0dc;
    private static final int PANEL = 0xff1a2b3a, INPUT = 0xff142533, LINE = 0xff344b5b;
    private static final int OPEN = 0xff213843;
    private static final int MATCH = LayoutParams.MATCH_PARENT, WRAP = LayoutParams.WRAP_CONTENT;

    private final State state;
    private final List<Group> groups;
    private final EditText search;
    private final Button clear;
    private final LinearLayout results;
    private final Map<String, TextView> summaries = new HashMap<>();
    private int columns, stateRevision;
    private LinearLayout openEditor;
    private String editorId = "";
    private boolean resettingSearch, positioned;
    private final ScrollView scroll;

    ScrollView scroller() { return scroll; }

    LauncherSettings(MainActivity activity, State state) {
        super(activity);
        this.state = state;
        stateRevision = state.revision;
        groups = LauncherSettingsCatalog.groups(activity);
        setOrientation(VERTICAL);
        setFocusableInTouchMode(true); // Opening Settings never summons the keyboard.
        setDescendantFocusability(FOCUS_BEFORE_DESCENDANTS);

        LinearLayout bar = new LinearLayout(activity);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(10), 0, dp(3), 0);
        bar.setBackground(box(INPUT, LINE, 1));
        addView(bar, new LayoutParams(MATCH, WRAP));

        search = new EditText(activity);
        search.setSingleLine(true);
        search.setTextSize(16);
        search.setTextColor(TEXT);
        search.setHintTextColor(MUTED);
        search.setHint("Search settings");
        search.setContentDescription("Search settings");
        search.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        search.setBackground(surface(INPUT, INPUT));
        search.setPadding(dp(6), 0, dp(4), 0);
        search.setMinHeight(dp(48));
        Drawable lens = LauncherChrome.icon(activity, "search");
        lens.setBounds(0, 0, dp(18), dp(18));
        search.setCompoundDrawablesRelative(lens, null, null, null);
        search.setCompoundDrawablePadding(dp(8));
        bar.addView(search, new LayoutParams(0, WRAP, 1));

        clear = new Button(activity);
        clear.setAllCaps(false);
        clear.setText("×");
        clear.setTextSize(22);
        clear.setTextColor(TEAL);
        clear.setMinWidth(0);
        clear.setMinimumWidth(0);
        clear.setPadding(0, 0, 0, 0);
        clear.setBackground(surface(INPUT, INPUT));
        clear.setContentDescription("Clear settings search");
        clear.setOnClickListener(v -> {
            search.setText("");
            search.requestFocus();
        });
        bar.addView(clear, new LayoutParams(dp(48), dp(48)));

        results = new LinearLayout(activity);
        results.setOrientation(VERTICAL);
        // Only the tiles scroll. Search is reachable even at the end of a long editor.
        scroll = new ScrollView(activity);
        scroll.addView(results);
        LayoutParams body = new LayoutParams(MATCH, MATCH);
        body.topMargin = dp(8);
        addView(scroll, body);

        search.setText(state.query);
        search.setSelection(Math.min(state.cursor, search.length()));
        search.setOnFocusChangeListener((v, focus) -> {
            if (state.revision == stateRevision && isAttachedToWindow()) state.searchFocused = focus;
        });
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {
                if (resettingSearch) return;
                state.query = s.toString();
                state.cursor = Math.min(s.length(), start + count);
                state.target = "";
                state.reveal = false;
                render();
                scroll.scrollTo(0, 0);
            }
            @Override public void afterTextChanged(Editable s) {}
        });
        search.setOnEditorActionListener((v, action, event) -> {
            if (action != EditorInfo.IME_ACTION_SEARCH) return false;
            if (searching() && results.getChildCount() > 0 && results.getChildAt(0).isClickable()) {
                results.getChildAt(0).performClick();
            } else {
                hideKeyboard();
            }
            return true;
        });
        columns = columnsFor(getResources().getConfiguration().screenWidthDp);
        render();
    }

    private boolean searching() { return !state.query.trim().isEmpty(); }

    private static String normalize(String value) {
        return WORD_BREAK.matcher(value.toLowerCase(Locale.ROOT)).replaceAll(" ").trim();
    }

    private int dp(int size) {
        return Math.round(size * getResources().getDisplayMetrics().density);
    }

    private int columnsFor(float widthDp) {
        return widthDp / Math.max(1f, getResources().getConfiguration().fontScale) >= 540 ? 2 : 1;
    }

    @Override protected void onMeasure(int width, int height) {
        if (MeasureSpec.getMode(width) != MeasureSpec.UNSPECIFIED) {
            int actual = columnsFor(MeasureSpec.getSize(width) / getResources().getDisplayMetrics().density);
            if (columns != actual) {
                columns = actual;
                if (!searching()) render();
            }
        }
        super.onMeasure(width, height);
    }

    private GradientDrawable box(int fill, int stroke, int width) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(fill);
        d.setCornerRadius(dp(8));
        d.setStroke(dp(width), stroke);
        return d;
    }

    private Drawable surface(int fill, int stroke) {
        return LauncherChrome.surface(getContext(), fill, stroke);
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView v = new TextView(getContext());
        v.setText(s);
        v.setTextSize(sp);
        v.setTextColor(color);
        v.setIncludeFontPadding(false);
        if (bold) v.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        return v;
    }

    private void render() {
        if (openEditor != null && openEditor.getParent() instanceof ViewGroup) {
            ((ViewGroup)openEditor.getParent()).removeView(openEditor);
        }
        results.removeAllViews();
        summaries.clear();
        clear.setVisibility(state.query.isEmpty() ? GONE : VISIBLE);
        if (searching()) {
            showMatches();
            return;
        }
        LinearLayout row = null;
        for (Group group : groups) {
            boolean expanded = group.id.equals(state.group);
            if (expanded) {
                closePartialRow(row);
                row = null;
                addExpanded(group);
            } else {
                if (row == null) {
                    row = new LinearLayout(getContext());
                    row.setBaselineAligned(false);
                    results.addView(row, new LayoutParams(MATCH, WRAP));
                }
                LayoutParams cell = new LayoutParams(0, MATCH, 1);
                if (row.getChildCount() > 0) cell.leftMargin = dp(8);
                cell.bottomMargin = dp(8);
                row.addView(tileHeader(group, false), cell);
                if (row.getChildCount() == columns) row = null;
            }
        }
        closePartialRow(row);
    }

    private void closePartialRow(LinearLayout row) {
        if (row != null && columns == 2 && row.getChildCount() == 1) {
            // The horizontal row measures both weighted cells with the same height mode.
            LayoutParams cell = new LayoutParams(0, MATCH, 1);
            cell.leftMargin = dp(8);
            row.addView(new View(getContext()), cell);
        }
    }

    private TextView labels(String title, String summary, LinearLayout parent) {
        LinearLayout labels = new LinearLayout(getContext());
        labels.setOrientation(VERTICAL);
        TextView name = text(title, 16, TEXT, true);
        labels.addView(name);
        TextView sub = text(summary, 13, MUTED, false);
        sub.setPadding(0, dp(2), 0, 0);
        labels.addView(sub);
        parent.addView(labels, new LayoutParams(0, WRAP, 1));
        return sub;
    }

    private LinearLayout actionRow(String description, int color) {
        LinearLayout row = new LinearLayout(getContext());
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(dp(60));
        row.setPadding(dp(12), dp(8), dp(12), dp(8));
        row.setBackground(surface(color, LINE));
        row.setClickable(true);
        row.setFocusable(true);
        row.setContentDescription(description);
        row.setAccessibilityDelegate(new AccessibilityDelegate() {
            @Override public void onInitializeAccessibilityNodeInfo(View host, AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(host, info);
                info.setClassName(Button.class.getName());
            }
        });
        return row;
    }

    private LinearLayout tileHeader(Group group, boolean expanded) {
        String summary = group.summary.get();
        LinearLayout head = actionRow(describe(group.title, summary, expanded), expanded ? OPEN : PANEL);
        head.setTag("settings-group-" + group.id);
        head.setSelected(expanded);
        ImageView well = new ImageView(getContext());
        well.setBackground(box(0xff263e4a, 0xff263e4a, 1));
        well.setPadding(dp(7), dp(7), dp(7), dp(7));
        well.setImageDrawable(LauncherChrome.icon(getContext(), group.id));
        LayoutParams badge = new LayoutParams(dp(33), dp(33));
        badge.rightMargin = dp(10);
        head.addView(well, badge);
        summaries.put(group.id, labels(group.title, summary, head));
        head.addView(text(expanded ? "⌃" : "⌄", 17, TEAL, true));
        head.setOnClickListener(v -> enterGroup(expanded ? "" : group.id, "", group.id));
        return head;
    }

    private String describe(String title, String summary, boolean expanded) {
        return title + ", " + summary + ", " + (expanded ? "expanded" : "collapsed");
    }

    private void addExpanded(Group group) {
        LinearLayout card = new LinearLayout(getContext());
        card.setOrientation(VERTICAL);
        card.setBackground(box(PANEL, LINE, 1));
        LayoutParams cell = new LayoutParams(MATCH, WRAP);
        cell.bottomMargin = dp(8);
        results.addView(card, cell);
        card.addView(tileHeader(group, true), new LayoutParams(MATCH, WRAP));
        if (openEditor == null || !editorId.equals(group.id)) {
            editorId = group.id;
            openEditor = new LinearLayout(getContext());
            openEditor.setOrientation(VERTICAL);
            openEditor.setPadding(dp(12), dp(4), dp(12), dp(10));
            group.editor.accept(openEditor);
        }
        card.addView(openEditor, new LayoutParams(MATCH, WRAP));
    }

    private void showMatches() {
        String normalized = normalize(state.query);
        if (!normalized.isEmpty()) {
            String[] words = normalized.split(" +");
            for (Group group : groups) {
                for (Entry entry : group.entries) {
                    if (!entry.matches(words, group.title)) continue;
                    LinearLayout match = actionRow(entry.title + ", " + group.title, PANEL);
                    labels(entry.title, group.title, match);
                    match.addView(text("›", 21, TEAL, true));
                    match.setOnClickListener(v -> enterGroup(group.id, entry.id, group.id));
                    LayoutParams lp = new LayoutParams(MATCH, WRAP);
                    lp.bottomMargin = dp(6);
                    results.addView(match, lp);
                }
            }
        }
        if (results.getChildCount() == 0) {
            results.addView(text("No settings match this search.", 15, MUTED, false));
        }
    }

    private void hideKeyboard() {
        InputMethodManager keyboard = (InputMethodManager)getContext().getSystemService(Context.INPUT_METHOD_SERVICE);
        if (keyboard != null) keyboard.hideSoftInputFromWindow(search.getWindowToken(), 0);
    }

    private void enterGroup(String groupId, String entryId, String headerId) {
        if (search.hasFocus()) {
            hideKeyboard();
            search.clearFocus();
        }
        state.open(groupId, entryId);
        stateRevision = state.revision;
        resettingSearch = true;
        search.setText("");
        resettingSearch = false;
        render();
        reveal(entryId, headerId);
    }

    /** Optional in-page Back behavior when there is no contextual task to return to. */
    boolean handleBack() {
        if (searching()) {
            hideKeyboard();
            search.setText("");
            return true;
        }
        if (state.group.isEmpty()) return false;
        enterGroup("", "", state.group);
        return true;
    }

    static void refreshSummaries(View from) {
        for (View v = from; v != null; ) {
            if (v instanceof LauncherSettings) {
                ((LauncherSettings)v).refreshVisibleSummaries();
                return;
            }
            ViewParent parent = v.getParent();
            v = parent instanceof View ? (View)parent : null;
        }
    }

    private void refreshVisibleSummaries() {
        for (Group g : groups) {
            TextView label = summaries.get(g.id);
            if (label == null) continue;
            String value = g.summary.get();
            if (!value.contentEquals(label.getText())) label.setText(value);
            View head = results.findViewWithTag("settings-group-" + g.id);
            if (head != null) head.setContentDescription(describe(g.title, value, g.id.equals(state.group)));
        }
    }

    /** Scroll only after the newly expanded card and its native controls have been measured. */
    private void whenLaidOut(Runnable action) {
        final int revision = stateRevision;
        ViewTreeObserver observer = getViewTreeObserver();
        observer.addOnPreDrawListener(new ViewTreeObserver.OnPreDrawListener() {
            @Override public boolean onPreDraw() {
                if (observer.isAlive()) observer.removeOnPreDrawListener(this);
                else getViewTreeObserver().removeOnPreDrawListener(this);
                if (isAttachedToWindow() && state.revision == revision) action.run();
                return true;
            }
        });
        invalidate();
    }

    private void reveal(String entryId, String headerId) {
        whenLaidOut(() -> {
            if (!searching()) focusEntry(entryId, headerId);
        });
    }

    private void focusEntry(String entryId, String headerId) {
        View target = entryId.isEmpty() || openEditor == null ? null : openEditor.findViewWithTag(entryId);
        if (target == null) target = results.findViewWithTag("settings-group-" + headerId);
        if (target != null) {
            // Avoid entering text mode on a touchscreen just by following a search result.
            // Disabled settings still scroll into view with their explanatory text.
            if (target.isEnabled() && target.isFocusable() && (!(target instanceof EditText) || !isInTouchMode())) {
                target.requestFocus();
            } else if (target instanceof ViewGroup) {
                for (View control : ((ViewGroup)target).getFocusables(FOCUS_FORWARD)) {
                    if (control.isEnabled() && !(control instanceof EditText) && control.requestFocus()) break;
                }
            }
            Rect bounds = new Rect(0, 0, target.getWidth(), Math.min(target.getHeight(), dp(90)));
            if (entryId.isEmpty()) {
                target.requestRectangleOnScreen(bounds, true);
            } else {
                // Leave room for the setting's caption above and its explanation below.
                scroll.offsetDescendantRectToMyCoords(target, bounds);
                scroll.scrollTo(0, Math.max(0, bounds.top - dp(36)));
            }
        }
        state.reveal = false;
    }

    private final ViewTreeObserver.OnScrollChangedListener onScroll = this::rememberScroll;

    private void rememberScroll() {
        if (positioned && state.revision == stateRevision) state.scrollY = scroll.getScrollY();
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        scroll.getViewTreeObserver().addOnScrollChangedListener(onScroll);
        whenLaidOut(() -> {
            if (state.searchFocused && searching()) search.requestFocus();
            if (state.reveal) focusEntry(state.target, state.group);
            else if (state.scrollY > 0) scroll.scrollTo(0, state.scrollY);
            positioned = true;
        });
    }

    @Override protected void onDetachedFromWindow() {
        if (scroll.getViewTreeObserver().isAlive()) {
            scroll.getViewTreeObserver().removeOnScrollChangedListener(onScroll);
        }
        positioned = false;
        super.onDetachedFromWindow();
    }
}
