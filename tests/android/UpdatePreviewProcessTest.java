package io.github.russianranger.lsb;

import android.content.Context;
import android.content.ContextWrapper;
import android.content.pm.ApplicationInfo;
import io.github.russianranger.lsb.core.FilesEx;
import java.io.File;
import java.io.IOException;
import java.util.Arrays;
import java.util.List;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,manifest=Config.NONE)
public class UpdatePreviewProcessTest {
    @Test public void preflightUsesBundledToolsAndIsolatedOutput() throws Exception {
        Context context = new ContextWrapper(RuntimeEnvironment.getApplication()) {
            @Override public ApplicationInfo getApplicationInfo() {
                ApplicationInfo app = new ApplicationInfo(super.getApplicationInfo());
                app.nativeLibraryDir = getFilesDir().getPath();
                return app;
            }
        };
        String[] reply = {"{\"format\":1,\"next_step\":0}"};
        File[] output = new File[1];
        ServerRuntime runtime = new ServerRuntime(context, builder -> {
            List<String> command = builder.command();
            assertEquals(Arrays.asList("/usr/bin/python3", "-B", "/opt/lsb-server/update_preview.py", "--solo"),
                    command.subList(command.size() - 4, command.size()));
            assertEquals("1", builder.environment().get("PROOT_NO_SECCOMP"));
            output[0] = builder.redirectOutput().file();
            FilesEx.text(output[0], reply[0]);
            return new ProcessBuilder("sh", "-c", "exit 0").start();
        });
        try {
            FilesEx.text(new File(runtime.root, "lsb-server-ready"), "ready");
            File request = new File(runtime.run, "request.json"), stop = new File(runtime.run, "stop");
            File supervisor = new File(runtime.logs, "supervisor.log");
            FilesEx.text(request, "prior request");
            FilesEx.text(stop, "stop");
            FilesEx.text(supervisor, "prior log");
            assertEquals(0, UpdatePreview.read(runtime, context.getCacheDir(), true).getInt("next_step"));
            assertFalse(output[0].exists());
            reply[0] = "invalid result";
            try {
                UpdatePreview.read(runtime, context.getCacheDir(), true);
                fail("An invalid preview must stay unknown");
            } catch (IOException expected) {
                assertTrue(expected.getMessage().contains("incomplete"));
            }
            assertFalse(output[0].exists());
            assertEquals("prior request", FilesEx.read(request, 64));
            assertEquals("stop", FilesEx.read(stop, 64));
            assertEquals("prior log", FilesEx.read(supervisor, 64));
            assertFalse(runtime.alive());
            assertFalse(new File(runtime.run, "status.json").exists());
        } finally {
            FilesEx.delete(runtime.home);
        }
    }
}
