package com.stockbook.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Arrays;

/**
 * Keeps the Stockbook app up to date by itself, like a phone software update:
 * checks the latest app on the Stockbook server (it keeps a copy, so this works while the code on
 * GitHub is private; GitHub release "apk-latest" is the fallback), asks "Update now?",
 * downloads it and opens Android's installer (one tap on Install).
 */
final class AppUpdater {
    static final String RELEASE = "https://github.com/StockBook07/StockBook/releases/download/apk-latest/";
    // Every 3 minutes while the app is open (and each time it is opened): a new app is offered almost at once.
    // The server copies a new app the moment GitHub has built it.
    private static final long CHECK_EVERY_MS = 3L * 60 * 1000;
    private static final long LATER_MS = 3L * 3600 * 1000;
    /** True while the Desk screen is locked for a supplier: don't ask about updates then. */
    static volatile boolean paused;

    private final Activity activity;
    private boolean busy;
    private JSONObject waitingForPermission; // update to continue once "install unknown apps" is allowed
    private AlertDialog asking; // the "Update now?" question, while it is on screen
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            check(false);
            handler.postDelayed(this, CHECK_EVERY_MS);
        }
    };

    AppUpdater(Activity activity) {
        this.activity = activity;
    }

    private SharedPreferences prefs() {
        return activity.getSharedPreferences("stockbook", Activity.MODE_PRIVATE);
    }

    /** The server's copy of the app ("" when no server is set yet). */
    private String serverApp() {
        String server = prefs().getString("server_url", "");
        if (server == null || server.isEmpty()) return "";
        while (server.endsWith("/")) server = server.substring(0, server.length() - 1);
        return server + "/api/app/";
    }

    /** This app's own files: Stockbook.apk + version.json, or StockbookMaster.apk + master-version.json. */
    private String apkName() { return activity.getString(R.string.apk_name); }
    private String versionFile() { return activity.getString(R.string.version_file); }
    private String appName() { return activity.getString(R.string.app_name); }

    /** Where to get the app when it must be installed by hand. */
    private String apkLink() {
        String s = serverApp();
        return s.isEmpty() ? RELEASE + apkName() : s + apkName();
    }

    long installedCode() {
        try {
            PackageInfo pi = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0);
            return Build.VERSION.SDK_INT >= 28 ? pi.getLongVersionCode() : pi.versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    String installedName() {
        try {
            return activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "";
        }
    }

    /** Called when the app opens / comes back: check now, then every few minutes while it stays open. */
    void onResume() {
        handler.removeCallbacks(tick);
        if (waitingForPermission != null && canInstall()) {
            JSONObject info = waitingForPermission;
            waitingForPermission = null;
            download(info);
            return;
        }
        handler.post(tick);
    }

    /** The app went to the background: stop looking until it comes back. */
    void onPause() {
        handler.removeCallbacks(tick);
    }

    /** manual = the person tapped "Check for app update": always check and always answer. */
    void check(boolean manual) {
        if (busy || (paused && !manual) || (asking != null && asking.isShowing())) return;
        long now = System.currentTimeMillis();
        if (!manual && now - prefs().getLong("update_checked_at", 0) < CHECK_EVERY_MS) return;
        prefs().edit().putLong("update_checked_at", now).apply();
        busy = true;
        new Thread(() -> {
            JSONObject info = null;
            for (String place : new String[]{serverApp(), RELEASE}) {
                if (place.isEmpty()) continue;
                try {
                    info = new JSONObject(new String(fetch(place + versionFile(), null), "UTF-8"));
                    if (!info.has("apk")) info.put("apk", place + apkName());
                    break;
                } catch (Exception ignored) {
                    info = null;
                }
            }
            final JSONObject got = info;
            activity.runOnUiThread(() -> {
                busy = false;
                if (activity.isFinishing()) return;
                if (got == null) {
                    if (manual) toast("Couldn't check for an app update. Is the internet on?");
                    return;
                }
                long code = got.optLong("versionCode", 0);
                if (code <= installedCode()) {
                    if (manual) toast("You have the newest " + appName() + " app (" + installedName() + ")");
                    return;
                }
                if (!manual && prefs().getLong("update_later_code", 0) == code
                        && now - prefs().getLong("update_later_at", 0) < LATER_MS) return;
                ask(got);
            });
        }).start();
    }

    private void ask(JSONObject info) {
        asking = new AlertDialog.Builder(activity)
                .setTitle(appName() + " update")
                .setMessage("A new version of the " + appName() + " app is ready (" + info.optString("versionName") + ").\n\n"
                        + "It takes about a minute. Your login and all data stay as they are.")
                .setPositiveButton("Update now", (d, w) -> download(info))
                .setNegativeButton("Later", (d, w) -> prefs().edit()
                        .putLong("update_later_code", info.optLong("versionCode"))
                        .putLong("update_later_at", System.currentTimeMillis()).apply())
                .show();
    }

    private boolean canInstall() {
        return Build.VERSION.SDK_INT < 26 || activity.getPackageManager().canRequestPackageInstalls();
    }

    private void download(JSONObject info) {
        if (!canInstall()) {
            waitingForPermission = info;
            new AlertDialog.Builder(activity)
                    .setTitle("Allow app updates")
                    .setMessage("One time only: on the next screen turn on \"Allow from this source\" for " + appName() + ", then come back.")
                    .setPositiveButton("OK", (d, w) -> {
                        try {
                            activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                    Uri.parse("package:" + activity.getPackageName())));
                        } catch (Exception e) {
                            toast("Open Settings > Apps > " + appName() + " > Install unknown apps, and allow it");
                        }
                    })
                    .setNegativeButton("Later", (d, w) -> waitingForPermission = null)
                    .show();
            return;
        }
        AlertDialog progress = new AlertDialog.Builder(activity)
                .setTitle("Updating " + appName())
                .setMessage("Downloading… 0%")
                .setCancelable(false)
                .show();
        busy = true;
        new Thread(() -> {
            String error = null;
            File apk = null;
            try {
                File dir = new File(activity.getCacheDir(), "updates");
                if (dir.exists()) {
                    File[] old = dir.listFiles();
                    if (old != null) for (File f : old) f.delete();
                } else if (!dir.mkdirs()) {
                    throw new Exception("no space on the phone");
                }
                apk = new File(dir, "Stockbook-" + info.optLong("versionCode") + ".apk");
                final File out = apk;
                try (FileOutputStream fos = new FileOutputStream(out)) {
                    fetch(info.optString("apk", RELEASE + apkName()), (data, n, done, total) -> {
                        fos.write(data, 0, n);
                        if (total > 0) {
                            int pct = (int) (done * 100 / total);
                            activity.runOnUiThread(() -> progress.setMessage("Downloading… " + pct + "%"));
                        }
                    });
                }
            } catch (Exception e) {
                error = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            }
            final String err = error;
            final File file = apk;
            activity.runOnUiThread(() -> {
                busy = false;
                try { progress.dismiss(); } catch (Exception ignored) { }
                if (err != null || file == null) {
                    toast("Update download failed: " + err + ". It will try again later.");
                    return;
                }
                install(file);
            });
        }).start();
    }

    private void install(File apk) {
        PackageManager pm = activity.getPackageManager();
        PackageInfo got = pm.getPackageArchiveInfo(apk.getAbsolutePath(), signatureFlag());
        if (got == null || !activity.getPackageName().equals(got.packageName)) {
            toast("The downloaded update was damaged. It will try again later.");
            apk.delete();
            return;
        }
        if (!sameSigner(got)) {
            // Older copies of the app were made with a different key: this one time it must be installed fresh
            new AlertDialog.Builder(activity)
                    .setTitle("Install the new app once")
                    .setMessage("This update can't replace the old app by itself (one time only).\n\n"
                            + "1. Uninstall " + appName() + " (long-press its icon > Uninstall).\n"
                            + "2. Open the link that comes next and install " + apkName() + ".\n\n"
                            + "After that, updates come by themselves. Your data is safe on the server; just log in again.")
                    .setPositiveButton("Open the link", (d, w) -> {
                        try {
                            activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(apkLink())));
                        } catch (Exception ignored) {
                        }
                    })
                    .setNegativeButton("Later", null)
                    .show();
            return;
        }
        Uri uri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".files", apk);
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(uri, "application/vnd.android.package-archive");
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            activity.startActivity(i);
        } catch (Exception e) {
            toast("Couldn't open the installer: " + e.getMessage());
        }
    }

    @SuppressWarnings("deprecation")
    private static int signatureFlag() {
        return Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
    }

    @SuppressWarnings("deprecation")
    private static Signature[] signers(PackageInfo pi) {
        if (pi == null) return null;
        if (Build.VERSION.SDK_INT >= 28) {
            return pi.signingInfo == null ? null : pi.signingInfo.getApkContentsSigners();
        }
        return pi.signatures;
    }

    /** True when the update is signed like the installed app (or it can't be told: let Android decide). */
    private boolean sameSigner(PackageInfo update) {
        try {
            Signature[] mine = signers(activity.getPackageManager().getPackageInfo(activity.getPackageName(), signatureFlag()));
            Signature[] theirs = signers(update);
            if (mine == null || theirs == null || mine.length == 0 || theirs.length == 0) return true;
            return Arrays.asList(theirs).containsAll(Arrays.asList(mine));
        } catch (Exception e) {
            return true;
        }
    }

    private interface Chunk {
        void write(byte[] data, int n, long done, long total) throws Exception;
    }

    /** GET a URL (follows GitHub's redirect). With a Chunk the body is streamed to it; otherwise returned. */
    private static byte[] fetch(String url, Chunk chunk) throws Exception {
        for (int hop = 0; hop < 5; hop++) {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(15000);
            c.setReadTimeout(30000);
            c.setInstanceFollowRedirects(false);
            c.setRequestProperty("User-Agent", "Stockbook-Android");
            int status = c.getResponseCode();
            if (status >= 300 && status < 400 && c.getHeaderField("Location") != null) {
                url = new URL(new URL(url), c.getHeaderField("Location")).toString();
                c.disconnect();
                continue;
            }
            if (status != 200) throw new Exception("server answered " + status);
            long total = c.getContentLengthLong();
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream mem = chunk == null ? new ByteArrayOutputStream() : null;
                byte[] buf = new byte[64 * 1024];
                long done = 0;
                int n;
                while ((n = in.read(buf)) > 0) {
                    done += n;
                    if (chunk != null) chunk.write(buf, n, done, total);
                    else mem.write(buf, 0, n);
                }
                return mem == null ? null : mem.toByteArray();
            } finally {
                c.disconnect();
            }
        }
        throw new Exception("too many redirects");
    }

    private void toast(String text) {
        Toast.makeText(activity, text, Toast.LENGTH_LONG).show();
    }
}
