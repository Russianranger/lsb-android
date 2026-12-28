package io.github.russianranger.lsb;

import android.app.Dialog;
import android.graphics.drawable.ColorDrawable;
import android.view.Window;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;

/**
 * The second screen's panels on the main screen, for a handheld with one screen or with
 * its lower panel turned off. The game keeps running behind it. Touch and controller both
 * work, and Back returns to the game.
 */
final class CompanionWindow extends Dialog {
    CompanionWindow(RuntimeActivity game) {
        super(game, android.R.style.Theme_Material_NoActionBar_Fullscreen);
        Window window = getWindow();
        window.setBackgroundDrawable(new ColorDrawable(CompanionStyle.BG));
        window.setWindowAnimations(0);
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout content = new LinearLayout(getContext());
        content.setOrientation(LinearLayout.VERTICAL);
        content.setBackgroundColor(CompanionStyle.BG);
        content.setOnApplyWindowInsetsListener(CompanionDisplay::insideTheFrame);
        CompanionView panels = new CompanionView(getContext(), game);
        panels.takeFocus();
        content.addView(panels, new LinearLayout.LayoutParams(-1, 0, 1));
        Button back = CompanionStyle.button(getContext(), "Back to the game", this::dismiss);
        LinearLayout.LayoutParams row = new LinearLayout.LayoutParams(-1, -2);
        int edge = CompanionStyle.dp(getContext(), 4);
        row.setMargins(edge, 0, edge, edge);
        content.addView(back, row);
        setContentView(content);
        window.setLayout(-1, -1);
    }
}
