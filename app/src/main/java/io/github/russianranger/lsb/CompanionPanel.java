package io.github.russianranger.lsb;

import org.json.JSONObject;

/** Only the visible tab may poll the map server or schedule work. */
interface CompanionPanel {
    void start();
    void stop();

    interface Reply {
        void accept(JSONObject reply, String error);
    }

    interface Host {
        boolean connected();
        boolean extended();
        /** True when the running map advertises this named feature. Older worlds keep their original controls. */
        default boolean supports(String feature) { return false; }
        /** Builds the visible tab again, for example once the map has reported its features. */
        default void reopen() { }
        boolean command(String command);
        void request(String action, String context, JSONObject args, Reply callback);
    }

    interface Keys {
        boolean shortcut(char letter);
        boolean key(int keysym);
    }
}
