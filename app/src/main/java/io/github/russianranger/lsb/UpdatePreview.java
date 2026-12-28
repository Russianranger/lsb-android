package io.github.russianranger.lsb;

import android.content.Context;
import io.github.russianranger.lsb.core.FilesEx;
import java.io.File;
import java.io.IOException;
import java.io.InterruptedIOException;
import java.util.concurrent.TimeUnit;
import org.json.JSONException;
import org.json.JSONObject;

/** Runs the selected-source preflight off the UI thread. The result is a snapshot. */
final class UpdatePreview {
    private UpdatePreview() {}

    static JSONObject read(Context context, boolean solo) throws IOException {
        return read(ServerRuntime.get(context), context.getCacheDir(), solo);
    }

    static JSONObject read(ServerRuntime runtime, File cache, boolean solo) throws IOException {
        File output = File.createTempFile("lsb-update-preview-", ".json", cache);
        Process child = null;
        try {
            child = runtime.startPreview(solo, output);
            child.getOutputStream().close();
            if (!child.waitFor(180, TimeUnit.SECONDS)) {
                throw new IOException("The preview timed out. You can check again from Build.");
            }
            if (child.exitValue() != 0) {
                throw new IOException("The server tools could not finish the preview. Check the selected source and try again.");
            }
            JSONObject result = new JSONObject(FilesEx.read(output, 131072));
            if (result.getInt("format") != 1 || !result.has("next_step")) {
                throw new IOException("The server tools returned an unsupported update preview.");
            }
            return result;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new InterruptedIOException("Update preview cancelled.");
        } catch (JSONException e) {
            throw new IOException("The server tools returned an incomplete update preview.", e);
        } finally {
            if (child != null && child.isAlive()) child.destroyForcibly();
            output.delete();
        }
    }
}
