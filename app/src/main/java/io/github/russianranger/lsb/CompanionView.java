package io.github.russianranger.lsb;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;

import org.json.JSONObject;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import static io.github.russianranger.lsb.CompanionStyle.*;

/** One touch-only set of panels per presentation, sharing the current game launch's private mailbox. */
final class CompanionView extends LinearLayout implements CompanionPanel.Host, CompanionPanel.Keys {
    private final RuntimeActivity game;
    private final FrameLayout body;
    private final SharedPreferences preferences;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final String[] tabs = {"Squadmates", "Map", "Inventory", "Guilds", "Actions"};
    private final Button[] selectors = new Button[tabs.length];
    private int selected;
    private CompanionPanel active;
    private SquadMenuClient menu;
    private boolean extended;
    private JSONObject features = new JSONObject();
    private volatile int generation;
    private ExecutorService worker;

    CompanionView(Context context, RuntimeActivity game) {
        super(context);
        this.game = game;
        preferences = context.getSharedPreferences("companion", Context.MODE_PRIVATE);
        String previous = preferences.getString("last_tab", tabs[0]);
        setOrientation(VERTICAL);
        setBackgroundColor(BG);
        setDescendantFocusability(FOCUS_BLOCK_DESCENDANTS);
        int edge = dp(context, 4);
        setPadding(edge, edge, edge, edge);
        LinearLayout navigation = new LinearLayout(context);
        navigation.setBaselineAligned(false);
        addView(navigation, new LayoutParams(-1, -2));
        boolean compact = context.getResources().getConfiguration().screenWidthDp < 450;
        for (int i = 0; i < tabs.length; i++) {
            if (tabs[i].equals(previous)) selected = i;
            final int index = i;
            Button button = button(context, i == 0 && compact ? "Squad" : tabs[i], () -> switchTab(index));
            button.setContentDescription(tabs[i]);
            button.setPadding(dp(context, 2), edge, dp(context, 2), edge);
            button.setTextSize(compact ? 12 : 15);
            button.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
            LayoutParams slot = new LayoutParams(0, -1, 1);
            if (i > 0) slot.leftMargin = edge;
            navigation.addView(button, slot);
            selectors[i] = button;
        }
        body = new FrameLayout(context);
        LayoutParams fill = new LayoutParams(-1, 0, 1);
        fill.topMargin = edge;
        addView(body, fill);
    }

    /** On the main screen the controller belongs to the panels while they are open. */
    void takeFocus() {
        setDescendantFocusability(FOCUS_AFTER_DESCENDANTS);
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        worker = Executors.newSingleThreadExecutor();
        showPanel();
    }

    @Override protected void onDetachedFromWindow() {
        closePanel();
        // A command already published must finish before the next viewer can reuse the mailbox.
        worker.shutdown();
        worker = null;
        super.onDetachedFromWindow();
    }

    private void switchTab(int index) {
        if (worker == null || index == selected) return;
        closePanel();
        selected = index;
        preferences.edit().putString("last_tab", tabs[selected]).apply();
        showPanel();
    }

    private void closePanel() {
        generation++;
        if (active != null) active.stop();
        active = null;
        menu = null;
        extended = false;
        features = new JSONObject();
        body.removeAllViews();
    }

    private void showPanel() {
        for (int i = 0; i < selectors.length; i++) {
            Button tab = selectors[i];
            tab.setSelected(i == selected);
            tab.setTextColor(i == selected ? GOLD : MUTED);
            tab.setBackground(tile(getContext(), i == selected));
        }
        switch (tabs[selected]) {
            case "Map": active = new CompanionMap(getContext(), this); break;
            case "Inventory":
                active = supports("storage") ? new CompanionStorage(getContext(), this, this) : new CompanionInventory(getContext(), this, this);
                break;
            case "Guilds": active = new CompanionGuilds(getContext(), this); break;
            case "Actions": active = new CompanionActions(getContext(), this, this); break;
            default: active = new CompanionSquad(getContext(), this);
        }
        body.addView((View) active, new FrameLayout.LayoutParams(-1, -1));
        active.start();
    }

    @Override public boolean connected() {
        // The game display can attach before the local map reports it is ready.
        if (menu == null && worker != null) {
            menu = RuntimeService.squadMenu(game);
            extended = menu != null && menu.supportsCompanion();
            if (menu != null) features = menu.features();
        }
        return menu != null;
    }
    @Override public boolean extended() { return connected() && extended; }
    @Override public boolean supports(String feature) { return connected() && features.optInt(feature) > 0; }
    @Override public void reopen() { if (worker != null) { closePanel(); showPanel(); } }
    @Override public boolean command(String command) { return game.companionCommand(command); }
    @Override public boolean shortcut(char letter) { return game.companionShortcut(letter); }
    @Override public boolean key(int keysym) { return game.companionKeys(keysym); }

    @Override public void request(String action, String context, JSONObject args, CompanionPanel.Reply callback) {
        if (worker == null) return;
        final int page = generation;
        SquadMenuClient origin = menu;
        worker.execute(() -> {
            if (page != generation) return;
            try {
                if (origin == null || RuntimeService.squadMenu(game) != origin) {
                    throw new IllegalStateException("Sign in to the managed solo world and reopen this tab.");
                }
                JSONObject reply = origin.request(action, context, args,
                    () -> page == generation && RuntimeService.currentSquadSession(origin));
                ui.post(() -> {
                    if (page != generation) return;
                    if (RuntimeService.currentSquadSession(origin)) callback.accept(reply, null);
                    else callback.accept(null, "The game session changed. Sign in again.");
                });
            } catch (Exception e) {
                String message = e.getMessage();
                ui.post(() -> {
                    if (page == generation) callback.accept(null, message == null ? "Could not read the game session." : message);
                });
            }
        });
    }
}
