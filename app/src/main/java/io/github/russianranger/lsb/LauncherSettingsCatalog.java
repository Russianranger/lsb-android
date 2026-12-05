package io.github.russianranger.lsb;

import java.util.Arrays;
import java.util.List;

final class LauncherSettingsCatalog {
    private LauncherSettingsCatalog() { }

    static List<LauncherSettings.Group> groups(MainActivity activity) {
        return Arrays.asList(
            WorldSettingsEditors.connection(activity),
            ClientSettingsEditors.client(activity),
            ClientSettingsEditors.display(activity),
            WorldSettingsEditors.controller(activity),
            WorldSettingsEditors.server(activity),
            WorldSettingsEditors.build(activity),
            ClientSettingsEditors.diagnostics(activity)
        );
    }
}
