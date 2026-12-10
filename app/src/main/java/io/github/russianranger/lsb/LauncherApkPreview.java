package io.github.russianranger.lsb;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import io.github.russianranger.lsb.core.SafeZip;
import java.io.*;
import java.nio.file.Files;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Base64;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.Arrays;
import java.util.HashSet;

/** Compares a user-selected APK using the platform's package metadata and signing details. */
final class LauncherApkPreview {
    private static final int BLOCK = 64 * 1024;
    private static final long MAX_BYTES = 512L * 1024 * 1024;
    private static final String SOLO_PREFIX = "assets/server/solo_world/";
    private static final Pattern FORMAT = Pattern.compile("(?m)^FORMAT[ \\t]*=[ \\t]*([0-9]+)[ \\t]*(?:#.*)?$");
    private static final long RESERVE = 16L * 1024 * 1024;

    private LauncherApkPreview() { }

    static synchronized String inspect(Context context, Uri document) throws IOException {
        if (!"content".equals(document.getScheme())) throw new IOException("Choose an APK from the file picker.");
        // PackageManager needs a seekable APK path. A fixed, private cache file is reused
        // if Android terminated the process mid-copy. Serializing callers protects rotation.
        File copy = new File(context.getCacheDir(), "launcher-update-preview.apk");
        try {
            try (InputStream input = context.getContentResolver().openInputStream(document);
                 OutputStream output = new FileOutputStream(copy)) {
                if (input == null) throw new IOException("The selected file could not be opened.");
                byte[] buffer = new byte[BLOCK];
                int count;
                long total = 0, nextSpaceCheck = 0;
                for (;;) {
                    SafeZip.checkCancelled();
                    count = input.read(buffer);
                    if (count < 0) break;
                    total += count;
                    if (total > MAX_BYTES) throw new IOException("Choose a launcher APK up to 512 MiB.");
                    if (total >= nextSpaceCheck) {
                        nextSpaceCheck = total + 4L * 1024 * 1024;
                        if (copy.getUsableSpace() < RESERVE + 4L * 1024 * 1024)
                            throw new IOException("More free space is needed to inspect this APK.");
                    }
                    output.write(buffer, 0, count);
                }
            }
            SafeZip.checkCancelled();
            PackageManager pm = context.getPackageManager();
            int flags = Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
            PackageInfo installed = pm.getPackageInfo(context.getPackageName(), flags);
            PackageInfo offered = pm.getPackageArchiveInfo(copy.getPath(), flags);
            if (offered == null) {
                offered = pm.getPackageArchiveInfo(copy.getPath(), 0);
                if (offered != null && installed.packageName.equals(offered.packageName))
                    return versions(installed, offered) + "\n\nSigning identity unavailable. Update compatibility is unverified.";
            }
            if (offered == null) throw new IOException("Android could not read this file as an APK.");
            String report = compare(installed, offered);
            if (!installed.packageName.equals(offered.packageName) ||
                    !sameSigners(signers(installed), signers(offered))) return report;
            return report + "\n\n" + compareSolo(new File(context.getPackageCodePath()), copy);
        } catch (PackageManager.NameNotFoundException error) {
            throw new IOException("Android could not identify the installed launcher.", error);
        } finally {
            Files.deleteIfExists(copy.toPath());
        }
    }

    static String compare(PackageInfo installed, PackageInfo offered) {
        String versions = versions(installed, offered);
        if (!installed.packageName.equals(offered.packageName))
            return versions + "\n\nDifferent application (" + offered.packageName + "). Choose an APK for " + installed.packageName + ".";
        Signature[] current = signers(installed);
        Signature[] next = signers(offered);
        if (current == null || current.length == 0 || next == null || next.length == 0)
            return versions + "\n\nSigning identity unavailable. Update compatibility is unverified.";
        if (!sameSigners(current, next)) {
            // A certificate in the candidate's history can indicate a legitimate forward
            // rotation. Public metadata doesn't expose every permission of that lineage.
            if (Build.VERSION.SDK_INT >= 28 && current.length == 1 && next.length == 1 && offered.signingInfo != null) {
                Signature[] history = offered.signingInfo.getSigningCertificateHistory();
                if (history != null && Arrays.asList(history).contains(current[0]))
                    return versions + "\n\nThe selected APK uses a rotated signing key. Android must confirm update compatibility.";
            }
            return versions + "\n\nDifferent signing identity. Choose a release signed for this installation.";
        }
        if (offered.applicationInfo != null && offered.applicationInfo.minSdkVersion > Build.VERSION.SDK_INT)
            return versions + "\n\nMatching signer. This APK requires Android API " + offered.applicationInfo.minSdkVersion + " or later.";
        long selectedCode = code(offered), installedCode = code(installed);
        if (selectedCode < installedCode) return versions + "\n\nMatching signer. The selected APK is an older build.";
        if (selectedCode == installedCode) return versions + "\n\nMatching signer. Both have the same version code.";
        return versions + "\n\nNewer build with the same package and signing identity.";
    }

    private static boolean sameSigners(Signature[] current, Signature[] offered) {
        return current != null && current.length != 0 && offered != null && offered.length != 0 &&
                new HashSet<>(Arrays.asList(current)).equals(new HashSet<>(Arrays.asList(offered)));
    }

    static String compareSolo(File installedApk, File offeredApk) throws InterruptedIOException {
        try {
            Map<String, String> installed = soloFiles(installedApk);
            Map<String, String> offered = soloFiles(offeredApk);
            String format = installed.get("__init__.py");
            if (installed.equals(offered))
                return "Solo format " + format + " and gameplay files match the installed launcher " +
                        "(patches, modules, settings and catalog).";
            return "Bundled solo rules differ (format " + format + " → " + offered.get("__init__.py") +
                    "). After installing, use the server update preview to check your selected source.";
        } catch (InterruptedIOException cancelled) {
            throw cancelled;
        } catch (IOException unavailable) {
            return "Bundled solo rules could not be compared.";
        }
    }

    // Hash the actual asset bytes. The package installer also contains maintenance
    // code, so only its declared solo format belongs to this gameplay comparison.
    private static Map<String, String> soloFiles(File apk) throws IOException {
        Map<String, String> files = new HashMap<>();
        byte[] buffer = new byte[BLOCK];
        try (ZipFile zip = new ZipFile(apk)) {
            if (zip.size() > 16384) throw new IOException("APK inventory is too large");
            long total = 0;
            for (Enumeration<? extends ZipEntry> entries = zip.entries(); entries.hasMoreElements();) {
                SafeZip.checkCancelled();
                ZipEntry entry = entries.nextElement();
                if (entry.isDirectory() || !entry.getName().startsWith(SOLO_PREFIX)) continue;
                String name = entry.getName().substring(SOLO_PREFIX.length());
                if (files.size() >= 2048 || files.containsKey(name)) throw new IOException("Unexpected solo inventory");
                MessageDigest hash;
                try { hash = MessageDigest.getInstance("SHA-256"); }
                catch (NoSuchAlgorithmException unavailable) { throw new IOException(unavailable); }
                ByteArrayOutputStream installer = name.equals("__init__.py") ? new ByteArrayOutputStream() : null;
                try (InputStream input = zip.getInputStream(entry)) {
                    int count;
                    while ((count = input.read(buffer)) != -1) {
                        SafeZip.checkCancelled();
                        total += count;
                        if (total > 32L * 1024 * 1024) throw new IOException("Solo inventory exceeds limit");
                        if (installer != null) {
                            if (installer.size() + count > 262144) throw new IOException("Unrecognized installer");
                            installer.write(buffer, 0, count);
                        } else {
                            hash.update(buffer, 0, count);
                        }
                    }
                }
                if (installer != null) {
                    Matcher version = FORMAT.matcher(new String(installer.toByteArray(), StandardCharsets.UTF_8));
                    if (!version.find()) throw new IOException("Missing solo format");
                    files.put(name, version.group(1));
                } else {
                    files.put(name, Base64.getEncoder().encodeToString(hash.digest()));
                }
            }
        }
        for (String required : Arrays.asList("__init__.py", "settings.py", "npc_prices.sql", "conquest.py", "auction.py",
                "patches/0001-personal-squad.patch", "modules/handheld_squad/lua/squad.lua", "modules/handheld_solo/gathering.lua")) {
            if (!files.containsKey(required)) throw new IOException("Incomplete solo inventory");
        }
        return files;
    }

    private static Signature[] signers(PackageInfo info) {
        Signature[] values = Build.VERSION.SDK_INT < 28 ? info.signatures :
                info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners();
        if (values == null || values.length == 0 || Arrays.asList(values).contains(null)) return null;
        return values;
    }

    private static String versions(PackageInfo installed, PackageInfo offered) {
        return "Installed launcher  " + version(installed) + "\nSelected APK  " + version(offered);
    }

    private static String version(PackageInfo info) {
        String name = info.versionName;
        if (name == null || name.isEmpty()) name = "Unknown version";
        else name = name.substring(0, Math.min(name.length(), 64)).replaceAll("[\\p{C}\\p{Zl}\\p{Zp}]", "");
        return name + " (code " + code(info) + ")";
    }

    private static long code(PackageInfo info) {
        return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
    }
}
