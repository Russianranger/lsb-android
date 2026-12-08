package io.github.russianranger.lsb;

import java.io.IOException;
import java.util.function.BooleanSupplier;

/** The companion can send a small fixed set of game shortcuts to the existing RFB input stream. */
final class CompanionInput {
    private static final int ESCAPE = 0xff1b, ENTER = 0xff0d, CONTROL = 0xffe3;
    private final boolean control;
    private final int[] taps;

    private CompanionInput(boolean control, int... taps) {
        this.control = control;
        this.taps = taps;
    }

    static CompanionInput key(int sym) {
        if (sym != ESCAPE && sym != ENTER && (sym < 0xffbe || sym > 0xffc6)) return null;
        return new CompanionInput(false, sym);
    }

    static CompanionInput shortcut(char key) {
        if ("iehacmjwbv".indexOf(key) < 0) return null;
        return new CompanionInput(true, key);
    }

    static CompanionInput command(String command) {
        if (!"/map".equals(command) && !"/sit".equals(command) && !"/fish".equals(command)) return null;
        // Escape closes an existing chat draft before the leading slash opens the command line.
        int[] keys = new int[command.length() + 2];
        keys[0] = ESCAPE;
        for (int i = 0; i < command.length(); i++) keys[i + 1] = command.charAt(i);
        keys[keys.length - 1] = ENTER;
        return new CompanionInput(false, keys);
    }

    /** Run on the serialized input worker. Keep key-down visible for a 30 Hz input poll. */
    void send(RfbConnection connection, BooleanSupplier current) throws IOException, InterruptedException {
        if (!current.getAsBoolean()) return;
        if (control) connection.key(CONTROL, true);
        try {
            if (control) Thread.sleep(40);
            for (int key : taps) {
                if (!current.getAsBoolean()) return;
                connection.key(key, true);
                try {
                    Thread.sleep(45);
                } finally {
                    connection.key(key, false);
                }
                if (key == ESCAPE || key == '/') Thread.sleep(45);
            }
        } finally {
            if (control) connection.key(CONTROL, false);
        }
    }
}
