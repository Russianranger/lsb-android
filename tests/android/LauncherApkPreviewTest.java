package io.github.russianranger.lsb;

import android.app.Activity;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.Signature;
import android.content.pm.SigningInfo;
import android.net.Uri;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.shadows.ShadowSigningInfo;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, manifest = Config.NONE)
public class LauncherApkPreviewTest {
    private final Signature ONE = new Signature(new byte[]{1}), TWO = new Signature(new byte[]{2});

    private PackageInfo info(String app, long code, Signature... signers) {
        PackageInfo p = new PackageInfo();
        p.packageName = app;
        p.setLongVersionCode(code);
        p.versionName = "0.8.8";
        p.signingInfo = new SigningInfo();
        ((ShadowSigningInfo) Shadow.extract(p.signingInfo)).setSignatures(signers);
        return p;
    }

    @Test public void comparesVersionsAndSigningIdentities() {
        PackageInfo installed = info("lsb", 90, ONE);
        assertTrue(LauncherApkPreview.compare(installed, info("lsb", 1L << 32, ONE)).contains("Newer build"));
        assertTrue(LauncherApkPreview.compare(installed, info("lsb", 89, ONE)).contains("older build"));
        assertTrue(LauncherApkPreview.compare(installed, info("lsb", 90, ONE)).contains("same version code"));
        assertTrue(LauncherApkPreview.compare(installed, info("lsb", 91, TWO)).contains("Different signing identity"));
        assertTrue(LauncherApkPreview.compare(installed, info("other", 91, ONE)).contains("Different application"));
        assertTrue(LauncherApkPreview.compare(installed, info("lsb", 91)).contains("unverified"));
        PackageInfo rotated = info("lsb", 91, TWO);
        ((ShadowSigningInfo) Shadow.extract(rotated.signingInfo)).setPastSigningCertificates(new Signature[]{ONE, TWO});
        assertTrue(LauncherApkPreview.compare(installed, rotated).contains("rotated signing key"));
        assertTrue(LauncherApkPreview.compare(info("lsb", 90, ONE, TWO), info("lsb", 91, TWO, ONE)).contains("Newer build"));
        assertTrue(LauncherApkPreview.compare(info("lsb", 90, ONE, TWO), info("lsb", 91, ONE)).contains("Different signing identity"));
    }

    @Test public void failedReadRemovesTheStagedApkAndKeepsTheSelectedDocument() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        Uri uri = Uri.parse("content://fixture/selected.apk");
        shadowOf(context.getContentResolver()).registerInputStream(uri, new InputStream() {
            public int read() throws IOException { throw new IOException("Picker file was removed"); }
        });
        try {
            LauncherApkPreview.inspect(context, uri);
            fail("Interrupted copy cannot yield a preview");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("removed"));
        }
        assertFalse(new File(context.getCacheDir(), "launcher-update-preview.apk").exists());
    }

    @Test public void usesLocalReadOnlyPickerAndReturnsOnCancellation() {
        ApkUpdateActivity activity = Robolectric.buildActivity(ApkUpdateActivity.class).setup().get();
        Intent picker = shadowOf(activity).getNextStartedActivityForResult().intent;
        assertEquals(Intent.ACTION_OPEN_DOCUMENT, picker.getAction());
        assertTrue(picker.hasCategory(Intent.CATEGORY_OPENABLE));
        assertTrue(picker.getBooleanExtra(Intent.EXTRA_LOCAL_ONLY, false));
        assertEquals("application/vnd.android.package-archive", picker.getType());
        activity.onActivityResult(1, Activity.RESULT_CANCELED, null);
        assertTrue(activity.isFinishing());
    }

    private File solo(String initializer, String item, boolean complete) throws IOException {
        File apk = File.createTempFile("solo-rules", ".apk", RuntimeEnvironment.getApplication().getCacheDir());
        try (ZipOutputStream zip = new ZipOutputStream(new FileOutputStream(apk))) {
            for (String path : new String[]{"__init__.py", "settings.py", "auction.py", "conquest.py", "npc_prices.sql",
                    "patches/0001-personal-squad.patch", "modules/handheld_squad/lua/squad.lua", "modules/handheld_solo/gathering.lua"}) {
                if (!complete && path.equals("settings.py")) continue;
                zip.putNextEntry(new ZipEntry("assets/server/solo_world/" + path));
                String value = path.equals("__init__.py") ? initializer : path.equals("npc_prices.sql") ? item : "data";
                zip.write(value.getBytes(StandardCharsets.UTF_8));
                zip.closeEntry();
            }
        }
        return apk;
    }

    @Test public void localSelectionProducesAResultAndOnlyDeletesThePrivateCopy() throws Exception {
        Context base = RuntimeEnvironment.getApplication();
        File source = solo("FORMAT = 6\n", "item", true);
        Context context = new ContextWrapper(base) {
            @Override public String getPackageCodePath() { return source.getPath(); }
        };
        File staged = new File(context.getCacheDir(), "launcher-update-preview.apk");
        PackageInfo installed = info(context.getPackageName(), 91, ONE);
        PackageInfo offered = info(context.getPackageName(), 92, ONE);
        shadowOf(context.getPackageManager()).installPackage(installed);
        shadowOf(context.getPackageManager()).setPackageArchiveInfo(staged.getPath(), offered);
        Uri uri = Uri.parse("content://fixture/picked.apk");
        byte[] original = Files.readAllBytes(source.toPath());
        shadowOf(context.getContentResolver()).registerInputStream(uri, new ByteArrayInputStream(original));
        try {
            String report = LauncherApkPreview.inspect(context, uri);
            assertTrue(report, report.contains("Newer build"));
            assertTrue(report, report.contains("Solo format 6"));
            assertFalse(staged.exists());
            assertArrayEquals(original, Files.readAllBytes(source.toPath()));
        } finally {
            Files.deleteIfExists(source.toPath());
        }
    }

    @Test public void recognizesFormatChangesSameSizeDataChangesAndUnverifiedBundles() throws Exception {
        File old = solo("FORMAT = 6\n", "a", true);
        File same = solo("# installer changed\nFORMAT = 6\n", "a", true);
        File data = solo("FORMAT = 6\n", "b", true);
        File format = solo("FORMAT = 7\n", "a", true);
        File incomplete = solo("FORMAT = 6\n", "a", false);
        try {
            assertTrue(LauncherApkPreview.compareSolo(old, same).contains("match the installed launcher"));
            assertTrue(LauncherApkPreview.compareSolo(old, data).contains("rules differ"));
            assertTrue(LauncherApkPreview.compareSolo(old, format).contains("6 → 7"));
            assertTrue(LauncherApkPreview.compareSolo(old, incomplete).contains("could not be compared"));
        } finally {
            for (File file : new File[]{old, same, data, format, incomplete}) Files.delete(file.toPath());
        }
    }
}
