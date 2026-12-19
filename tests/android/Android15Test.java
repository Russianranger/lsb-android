package io.github.russianranger.lsb;

import org.junit.experimental.runners.Enclosed;
import org.junit.runner.RunWith;
import org.robolectric.annotation.Config;

/** The screens that 0.9.0 changes, once more on Android 15. Every other test runs on the Thor's Android 13. */
@RunWith(Enclosed.class)
public class Android15Test {
    @Config(sdk = 35) public static class Parties extends CompanionPlansTest {}
    @Config(sdk = 35) public static class Roster extends CompanionSquadTest {}
    @Config(sdk = 35) public static class Panels extends CompanionViewTest {}
    @Config(sdk = 35) public static class SecondScreen extends CompanionDisplayTest {}
    @Config(sdk = 35) public static class Floors extends CompanionMapTest {}
    @Config(sdk = 35) public static class GameMenu extends SquadmatesDialogTest {}
    @Config(sdk = 35) public static class SoloRules extends SoloRulesEditorTest {}
    @Config(sdk = 35) public static class Settings extends LauncherSettingsTest {}
    @Config(sdk = 35) public static class UpdatePreview extends BuildUpdateActivityTest {}
    @Config(sdk = 35) public static class Play extends PlaySetupTest {}
    @Config(sdk = 35) public static class Server extends ServerPageTest {}
}
