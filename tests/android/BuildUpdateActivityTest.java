package io.github.russianranger.lsb;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import java.io.File;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import io.github.russianranger.lsb.core.FilesEx;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33, manifest=Config.NONE)
@LooperMode(LooperMode.Mode.PAUSED)
public class BuildUpdateActivityTest {
    private static TextView find(View view, String prefix) {
        if (view instanceof TextView && ((TextView)view).getText().toString().startsWith(prefix)) return (TextView)view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)view;
            for (int i = 0; i < group.getChildCount(); i++) {
                TextView found = find(group.getChildAt(i), prefix);
                if (found != null) return found;
            }
        }
        return null;
    }

    @Test public void buildPageOpensPreviewAndRoutesResultToRequestedStep() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        Intent intent = new Intent(context, MainActivity.class).putExtra("tab", "Build");
        org.robolectric.android.controller.ActivityController<MainActivity> controller =
                Robolectric.buildActivity(MainActivity.class, intent).setup();
        try {
            MainActivity activity = controller.get();
            View root = activity.findViewById(android.R.id.content);
            find(root, "Preview update").performClick();
            org.robolectric.shadows.ShadowActivity.IntentForResult launched = Shadows.shadowOf(activity).getNextStartedActivityForResult();
            assertEquals(BuildUpdateActivity.class.getName(), launched.intent.getComponent().getClassName());
            assertEquals(BuildUpdateActivity.REQUEST, launched.requestCode);
            activity.onActivityResult(launched.requestCode, Activity.RESULT_OK, new Intent().putExtra(BuildUpdateActivity.STEP, 4));
            assertNotNull(find(activity.findViewById(android.R.id.content), "No staged build/database pair"));
        } finally { controller.pause().stop().destroy(); }
    }

    @Test public void newPlayerCanPreviewWithoutInstallingServerAndReturnToSource() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        FilesEx.delete(new File(MainActivity.storage(context), "server"));
        org.robolectric.android.controller.ActivityController<BuildUpdateActivity> controller =
                Robolectric.buildActivity(BuildUpdateActivity.class).setup();
        try {
            BuildUpdateActivity activity = controller.get();
            View root = activity.findViewById(android.R.id.content);
            assertNotNull(find(root, "Fetch or import the server source"));
            assertNotNull(find(root, "Installed launcher"));
            assertNotNull(find(root, "Deployed server · None"));
            find(root, "Compare a launcher APK").performClick();
            assertEquals(ApkUpdateActivity.class.getName(), Shadows.shadowOf(activity).getNextStartedActivity().getComponent().getClassName());
            find(root, "View storage breakdown").performClick();
            assertEquals(BackupBrowserActivity.class.getName(), Shadows.shadowOf(activity).getNextStartedActivity().getComponent().getClassName());
            find(root, "Open Step 1 · Select source").performClick();
            assertEquals(Activity.RESULT_OK, Shadows.shadowOf(activity).getResultCode());
            assertEquals(1, Shadows.shadowOf(activity).getResultIntent().getIntExtra(BuildUpdateActivity.STEP, -1));
        } finally { controller.pause().stop().destroy(); }
    }

    @Test public void previewShowsSelectionsPatchFailuresAndWarmBuildWithoutGuessingBinaryCounts() throws Exception {
        org.robolectric.android.controller.ActivityController<BuildUpdateActivity> controller =
                Robolectric.buildActivity(BuildUpdateActivity.class).create();
        try {
            BuildUpdateActivity activity = controller.get();
            View root = activity.findViewById(android.R.id.content);
            JSONObject source = new JSONObject().put("commit", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
                    .put("repository", "LandSandBoat/server").put("expected_client", "30260904_1").put("solo_world", 6);
            JSONObject result = new JSONObject()
                    .put("installed", new JSONObject().put("selected_source", source).put("solo_world", 5).put("expected_client", "30251204_1"))
                    .put("selected", source)
                    .put("patches", new JSONObject().put("state", "compatible").put("checked",9).put("total",9))
                    .put("workspace", new JSONObject().put("state","reusable").put("message","Step 2 can reuse the saved workspace."))
                    .put("next_step",2).put("reason","Build the selected source in Step 2.");
            activity.showResult(result);
            assertNotNull(find(root, "Deployed server · LandSandBoat/server @ aaaaaaaaaaaa · Solo format 5"));
            assertNotNull(find(root, "Selected server · LandSandBoat/server @ aaaaaaaaaaaa · Solo format 6"));
            assertNotNull(find(root, "Expected FFXI client · 30251204_1 → 30260904_1"));
            assertNotNull(find(root, "Solo patches · 9 of 9 compatible"));
            assertNotNull(find(root, "Compiled files · Step 2 can reuse"));
            assertNull(find(root, "Server executables reused"));
            assertNotNull(find(root, "Open Step 2 · Build"));
            result.put("patches", new JSONObject().put("state","incompatible").put("message","0006-short-quest-waits.patch differs"))
                    .put("next_step",1).put("reason","Choose the supported solo source.");
            activity.showResult(result);
            assertNotNull(find(root, "Solo patches · 0006-short-quest-waits.patch differs"));
            assertNotNull(find(root, "Open Step 1 · Select source"));
            assertNull(find(root, "Open Step 2 · Build"));
        } finally { controller.destroy(); }
    }
}
