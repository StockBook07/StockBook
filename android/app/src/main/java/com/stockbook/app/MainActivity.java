package com.stockbook.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.KeyguardManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;
import android.print.PageRange;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintDocumentInfo;
import android.print.PrintManager;
import android.os.Build;
import android.os.Environment;
import android.media.MediaScannerConnection;
import android.provider.ContactsContract;
import android.provider.MediaStore;
import android.provider.Settings;
import android.speech.RecognizerIntent;
import android.webkit.CookieManager;
import android.text.InputType;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import com.google.mlkit.vision.barcode.common.Barcode;
import com.google.mlkit.vision.codescanner.GmsBarcodeScanner;
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions;
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * Stockbook Android app: shows the Stockbook server (the shop computer or your own
 * server) full screen, remembers the login, and adds phone features: camera photos,
 * sharing order lists to WhatsApp, and opening PDFs.
 */
public class MainActivity extends Activity {

    private static final String PREFS = "stockbook";
    private static final String KEY_URL = "server_url";
    /** The shop's Stockbook server: a new install opens it straight away (login page), nothing to type.
     *  It can still be changed: Back button → "Change server address" (e.g. the shop Wi-Fi address). */
    static final String DEFAULT_URL = "https://stockbook07.duckdns.org";
    private static final int REQ_FILE = 41;
    private static final int REQ_VOICE = 42;
    private static final int REQ_NOTIFY = 43;
    private static final int REQ_WEB_PERMS = 44;
    private static final int REQ_CAMERA_PHOTO = 45;
    private static final int REQ_STORAGE = 46;
    private static final int REQ_CONTACT = 46;
    private static final int REQ_UNLOCK = 47;

    /** True while the app is on screen (the background check then stays quiet). */
    static volatile boolean visible = false;

    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private Uri cameraUri;
    private boolean pickMultiple; // the page asked for several files (e.g. notebook pages)
    private PermissionRequest pendingWebPermission;
    private AppUpdater updater;
    private String unlockCallback;
    private QuickUnlock quickUnlock;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        updater = new AppUpdater(this);
        quickUnlock = new QuickUnlock(this);
        String url = prefs().getString(KEY_URL, null);
        if (url == null || url.isEmpty()) {
            url = DEFAULT_URL;
            prefs().edit().putString(KEY_URL, url).apply(); // the background order alerts use it too
        }
        showWeb(url);
    }

    /** Is the phone in dark mode right now? */
    private boolean phoneNight() {
        return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    /** Status bar and bottom bar follow Stockbook's light / dark look. */
    private void setBars(boolean dark) {
        getWindow().setStatusBarColor(Color.parseColor(dark ? "#0E1615" : "#0F766E"));
        getWindow().setNavigationBarColor(Color.parseColor(dark ? "#0E1615" : "#F5FAF9"));
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            View d = getWindow().getDecorView();
            int f = d.getSystemUiVisibility();
            f = dark ? (f & ~View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR) : (f | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
            d.setSystemUiVisibility(f);
        }
    }

    @Override
    public void onConfigurationChanged(Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        // The phone switched light / dark while Stockbook was open: tell the page ("Auto" mode follows it)
        if (web != null) web.evaluateJavascript("window.dispatchEvent(new Event('stockbook-system-theme'))", null);
    }

    @Override
    protected void onResume() {
        super.onResume();
        visible = true;
        updater.onResume(); // new app version? (checked now and every few minutes while open)
    }

    @Override
    protected void onPause() {
        super.onPause();
        updater.onPause();
        visible = false;
        try {
            CookieManager.getInstance().flush();
        } catch (Exception ignored) {
        }
    }

    /** Calls window.<fn>(value) in the web app. */
    private void callJs(String fn, String value) {
        runOnUiThread(() -> {
            if (web == null) return;
            String arg = value == null ? "null" : JSONObject.quote(value);
            web.evaluateJavascript("window." + fn + " && window." + fn + "(" + arg + ")", null);
        });
    }

    private SharedPreferences prefs() {
        return getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    // ---------- First screen: which server to connect to ----------
    private void showSetup(String error) {
        web = null;
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(28), dp(56), dp(28), dp(28));
        box.setBackgroundColor(Color.parseColor("#F5FAF9"));

        TextView title = new TextView(this);
        title.setText(getString(R.string.app_name));
        title.setTextSize(34);
        title.setTypeface(Typeface.SERIF);
        title.setTextColor(Color.parseColor("#0F766E"));
        box.addView(title);

        TextView info = new TextView(this);
        info.setText("Enter your Stockbook server address.\n\n"
                + "On the shop Wi-Fi: the 'Shop Wi-Fi' address from the black Stockbook window, e.g. http://192.168.1.5:8000\n"
                + "Your own server: e.g. https://myshop.duckdns.org\n"
                + "The shop's server: " + DEFAULT_URL);
        info.setTextSize(15);
        info.setTextColor(Color.parseColor("#5B6F6B"));
        info.setPadding(0, dp(12), 0, dp(20));
        box.addView(info);

        final EditText input = new EditText(this);
        input.setHint("http://192.168.1.5:8000  or  https://myshop.duckdns.org");
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setSingleLine(true);
        String current = prefs().getString(KEY_URL, "");
        input.setText(current.isEmpty() ? DEFAULT_URL : current);
        box.addView(input, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        if (error != null) {
            TextView err = new TextView(this);
            err.setText(error);
            err.setTextColor(Color.parseColor("#B04A3A"));
            err.setPadding(0, dp(10), 0, 0);
            box.addView(err);
        }

        Button save = new Button(this);
        save.setText("Connect");
        save.setTextColor(Color.WHITE);
        save.setBackgroundColor(Color.parseColor("#0F766E"));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52));
        lp.topMargin = dp(20);
        box.addView(save, lp);
        save.setOnClickListener(v -> {
            String u = input.getText().toString().trim();
            if (u.isEmpty()) {
                showSetup("Please enter the address.");
                return;
            }
            u = normalizeAddress(u);
            prefs().edit().putString(KEY_URL, u).apply();
            showWeb(u);
        });
        setContentView(box);
    }

    // ---------- The app itself ----------
    private void showWeb(String url) {
        web = new WebView(this);
        // See-through until the first page is drawn, so the opening logo stays instead of a white flash
        web.setBackgroundColor(Color.TRANSPARENT);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);          // keeps the login (until the password changes)
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(false);
        s.setSupportZoom(false);
        s.setUserAgentString(s.getUserAgentString() + " StockbookApp/" + BuildConfigHolder.version(this));
        web.addJavascriptInterface(new Bridge(), "StockbookAndroid");

        final String base = url;
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                Uri b = Uri.parse(base);
                if (u.getHost() != null && u.getHost().equalsIgnoreCase(b.getHost())) return false;
                // Other links (e.g. WhatsApp) open in their own app
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (ActivityNotFoundException ignored) {
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String loaded) {
                // The page is on screen: drop the opening logo behind it
                int bg = Color.parseColor(phoneNight() ? "#0E1615" : "#F5FAF9");
                getWindow().setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(bg));
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) showOffline(base, String.valueOf(error.getDescription()));
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                pickMultiple = params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE;
                boolean images = true;
                for (String t : params.getAcceptTypes()) {
                    if (t != null && !t.trim().isEmpty() && !t.trim().startsWith("image/")) images = false;
                }
                if (!images) { // e.g. an Excel or Tally file: any file, no camera
                    openAnyFilePicker();
                    return true;
                }
                // Taking a photo needs the camera permission (asked once)
                if (!has(android.Manifest.permission.CAMERA)) {
                    requestPermissions(new String[]{android.Manifest.permission.CAMERA}, REQ_CAMERA_PHOTO);
                } else {
                    openPhotoPicker();
                }
                return true;
            }

            /** The page asks for the camera (barcode scanner) or microphone (voice): ask Android, then allow it. */
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(() -> {
                    List<String> need = new ArrayList<>();
                    for (String r : request.getResources()) {
                        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r) && !has(android.Manifest.permission.CAMERA)) {
                            need.add(android.Manifest.permission.CAMERA);
                        } else if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r) && !has(android.Manifest.permission.RECORD_AUDIO)) {
                            need.add(android.Manifest.permission.RECORD_AUDIO);
                        }
                    }
                    if (need.isEmpty()) {
                        grantAllowed(request);
                        return;
                    }
                    if (pendingWebPermission != null) pendingWebPermission.deny();
                    pendingWebPermission = request;
                    requestPermissions(need.toArray(new String[0]), REQ_WEB_PERMS);
                });
            }
        });

        setContentView(web);
        web.loadUrl(url + getString(R.string.start_path)); // Stockbook Master opens /master
    }

    private void showOffline(String url, String reason) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setPadding(dp(28), dp(28), dp(28), dp(28));
        box.setBackgroundColor(Color.parseColor("#F5FAF9"));

        TextView t = new TextView(this);
        t.setText("Can't reach Stockbook");
        t.setTextSize(24);
        t.setTypeface(Typeface.SERIF);
        t.setTextColor(Color.parseColor("#1A2E2C"));
        t.setGravity(Gravity.CENTER);
        box.addView(t);

        TextView d = new TextView(this);
        d.setText("Check the internet connection and that the Stockbook server is on.\n\n" + url + "\n(" + reason + ")");
        d.setTextColor(Color.parseColor("#5B6F6B"));
        d.setGravity(Gravity.CENTER);
        d.setPadding(0, dp(12), 0, dp(20));
        box.addView(d);

        Button retry = new Button(this);
        retry.setText("Try again");
        retry.setOnClickListener(v -> showWeb(url));
        box.addView(retry);

        // A Stockbook computer on the Wi-Fi (192.168..., 10..., 100...) answers on http://, not https://
        Uri parsed = Uri.parse(url);
        if ("https".equalsIgnoreCase(parsed.getScheme()) && isIpOrLocal(parsed.getHost())) {
            final String httpUrl = "http://" + url.substring("https://".length());
            Button useHttp = new Button(this);
            useHttp.setText("Try " + httpUrl);
            useHttp.setOnClickListener(v -> {
                prefs().edit().putString(KEY_URL, httpUrl).apply();
                showWeb(httpUrl);
            });
            box.addView(useHttp);
        }

        // Every shop uses the same Stockbook address, so this only shows on a phone set to another address
        if (!DEFAULT_URL.equals(url)) {
            Button change = new Button(this);
            change.setText("Change server address");
            change.setOnClickListener(v -> showSetup(null));
            box.addView(change);
        }
        setContentView(box);
    }

    /** Adds http:// for Wi-Fi / IP addresses and https:// for names like myshop.duckdns.org. */
    static String normalizeAddress(String typed) {
        String u = typed.trim().replace(" ", "");
        if (!u.startsWith("http://") && !u.startsWith("https://")) {
            String host = u.split("[/:]", 2)[0];
            u = (isIpOrLocal(host) ? "http://" : "https://") + u;
        }
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        return u;
    }

    static boolean isIpOrLocal(String host) {
        if (host == null) return false;
        String h = host.toLowerCase();
        return h.equals("localhost") || h.endsWith(".local") || h.matches("\\d{1,3}(\\.\\d{1,3}){3}");
    }

    private boolean has(String permission) {
        return checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    /** Allow the page only what Android allowed (camera and/or microphone). */
    private void grantAllowed(PermissionRequest request) {
        List<String> ok = new ArrayList<>();
        for (String r : request.getResources()) {
            if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r) && has(android.Manifest.permission.CAMERA)) ok.add(r);
            else if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r) && has(android.Manifest.permission.RECORD_AUDIO)) ok.add(r);
        }
        if (ok.isEmpty()) request.deny();
        else request.grant(ok.toArray(new String[0]));
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        boolean deniedForGood = false;
        for (int i = 0; i < permissions.length; i++) {
            if (results.length > i && results[i] != PackageManager.PERMISSION_GRANTED
                    && !shouldShowRequestPermissionRationale(permissions[i])) deniedForGood = true;
        }
        if (requestCode == REQ_WEB_PERMS && pendingWebPermission != null) {
            grantAllowed(pendingWebPermission);
            pendingWebPermission = null;
        } else if (requestCode == REQ_CAMERA_PHOTO) {
            openPhotoPicker();  // with the camera if allowed, otherwise the gallery only
        }
        if (deniedForGood && (requestCode == REQ_WEB_PERMS || requestCode == REQ_CAMERA_PHOTO)) {
            new AlertDialog.Builder(this)
                    .setTitle("Permission needed")
                    .setMessage("Stockbook needs the camera / microphone for this. Open the app settings, tap Permissions and allow them.")
                    .setPositiveButton("Open settings", (d, w) -> {
                        try {
                            startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
                        } catch (Exception ignored) {
                        }
                    })
                    .setNegativeButton("Not now", null)
                    .show();
        }
    }

    // ---------- Photos: camera or gallery ----------
    /** Excel / CSV / Tally files: the phone's file picker for any kind of file. */
    private void openAnyFilePicker() {
        Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
        pick.addCategory(Intent.CATEGORY_OPENABLE);
        pick.setType("*/*");
        pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, pickMultiple);
        cameraUri = null;
        try {
            startActivityForResult(Intent.createChooser(pick, "Choose a file"), REQ_FILE);
        } catch (ActivityNotFoundException e) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);
            fileCallback = null;
        }
    }

    private void openPhotoPicker() {
        Intent gallery = new Intent(Intent.ACTION_GET_CONTENT);
        gallery.addCategory(Intent.CATEGORY_OPENABLE);
        gallery.setType("image/*");
        gallery.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, pickMultiple); // several notebook pages at once

        List<Intent> extra = new ArrayList<>();
        cameraUri = null;
        if (has(android.Manifest.permission.CAMERA)) try {
            File photo = new File(getCacheDir(), "photo-" + System.currentTimeMillis() + ".jpg");
            cameraUri = FileProvider.getUriForFile(this, getPackageName() + ".files", photo);
            Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            camera.putExtra(MediaStore.EXTRA_OUTPUT, cameraUri);
            camera.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            extra.add(camera);
        } catch (Exception e) {
            cameraUri = null;
        }

        Intent chooser = Intent.createChooser(gallery, "Add a photo");
        chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, extra.toArray(new Intent[0]));
        try {
            startActivityForResult(chooser, REQ_FILE);
        } catch (ActivityNotFoundException e) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);
            fileCallback = null;
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_UNLOCK) {
            // Desk screen: the phone's own lock (PIN / pattern / fingerprint) was confirmed (or not)
            if (unlockCallback != null) callJs(unlockCallback, resultCode == RESULT_OK ? "1" : "");
            unlockCallback = null;
            return;
        }
        if (requestCode == REQ_CONTACT) {
            String json = null;
            if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                try (Cursor c = getContentResolver().query(data.getData(), new String[]{
                        ContactsContract.CommonDataKinds.Phone.NUMBER,
                        ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME}, null, null, null)) {
                    if (c != null && c.moveToFirst()) {
                        JSONObject o = new JSONObject();
                        o.put("phone", c.getString(0) == null ? "" : c.getString(0));
                        o.put("name", c.getString(1) == null ? "" : c.getString(1));
                        json = o.toString();
                    }
                } catch (Exception e) {
                    Toast.makeText(this, "Couldn't read that contact", Toast.LENGTH_LONG).show();
                }
            }
            callJs("__stockbookContact", json);
            return;
        }
        if (requestCode == REQ_VOICE) {
            String said = "";
            if (resultCode == RESULT_OK && data != null) {
                ArrayList<String> res = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
                if (res != null && !res.isEmpty()) said = res.get(0);
            }
            callJs("__stockbookVoice", said);
            return;
        }
        if (requestCode != REQ_FILE || fileCallback == null) return;
        Uri[] result = null;
        if (resultCode == RESULT_OK) {
            if (pickMultiple && data != null && data.getClipData() != null && data.getClipData().getItemCount() > 1) {
                int n = data.getClipData().getItemCount();
                result = new Uri[n];
                for (int i = 0; i < n; i++) result[i] = data.getClipData().getItemAt(i).getUri();
            } else if (data != null && data.getData() != null) {
                result = new Uri[]{data.getData()};
            } else if (data != null && data.getClipData() != null && data.getClipData().getItemCount() > 0) {
                result = new Uri[]{data.getClipData().getItemAt(0).getUri()};
            } else if (cameraUri != null) {
                result = new Uri[]{cameraUri};
            }
        }
        fileCallback.onReceiveValue(result);
        fileCallback = null;
    }

    @Override
    public void onBackPressed() {
        if (web == null) {
            super.onBackPressed();
            return;
        }
        // One step back, decided by the web app: close the open box / list / menu, else the page before.
        // Nothing left to go back to: the app goes to the background (no "Close the app?" question).
        web.evaluateJavascript("(function(){try{return window.stockbookBack?(window.stockbookBack()?'1':'0'):'n'}catch(e){return 'n'}})()", v -> {
            if (v != null && v.contains("1")) return;
            if (v != null && v.contains("n") && web.canGoBack()) {
                web.goBack();
                return;
            }
            moveTaskToBack(true);
        });
    }

    // ---------- Called from the web app ----------
    private class Bridge {
        /** Can this app be opened with the phone's fingerprint or face? */
        @JavascriptInterface
        public boolean canQuickUnlock() {
            return quickUnlock.available();
        }

        /** Makes this phone's key and signs text with it; window[callback](json), see QuickUnlock. */
        @JavascriptInterface
        public void quickUnlockNew(String callback, String text, String title) {
            if (callback == null || !callback.matches("[A-Za-z_$][A-Za-z0-9_$]*") || text == null) return;
            runOnUiThread(() -> quickUnlock.create(text, title, json -> callJs(callback, json)));
        }

        /** Asks for the fingerprint or face and signs text; window[callback](json). */
        @JavascriptInterface
        public void quickUnlockSign(String callback, String text, String title) {
            if (callback == null || !callback.matches("[A-Za-z_$][A-Za-z0-9_$]*") || text == null) return;
            runOnUiThread(() -> quickUnlock.sign(text, title, json -> callJs(callback, json)));
        }

        @JavascriptInterface
        public void quickUnlockForget() {
            quickUnlock.forget();
        }

        /** Desk screen: can the phone's own lock (PIN, pattern, fingerprint) be asked for? */
        @JavascriptInterface
        public boolean canConfirmPhoneLock() {
            KeyguardManager km = (KeyguardManager) getSystemService(Context.KEYGUARD_SERVICE);
            return km != null && km.isDeviceSecure();
        }

        /** Desk screen: ask for the phone's own lock; the answer goes to window[callback]("1" or ""). */
        @JavascriptInterface
        public void confirmPhoneLock(String callback) {
            if (callback == null || !callback.matches("[A-Za-z_$][A-Za-z0-9_$]*")) return;
            runOnUiThread(() -> {
                KeyguardManager km = (KeyguardManager) getSystemService(Context.KEYGUARD_SERVICE);
                Intent ask = km == null ? null : km.createConfirmDeviceCredentialIntent("Unlock Stockbook", "Use the phone's lock to unlock the supplier list");
                if (ask == null) {
                    callJs(callback, "");
                    return;
                }
                unlockCallback = callback;
                try { stopLockTask(); } catch (Exception ignored) { } // the lock screen can't open while the app is pinned
                try {
                    startActivityForResult(ask, REQ_UNLOCK);
                } catch (ActivityNotFoundException e) {
                    unlockCallback = null;
                    callJs(callback, "");
                }
            });
        }

        /** Desk screen locked: keep the app on the screen (Home / Recent apps don't leave it). */
        @JavascriptInterface
        public void pinApp() {
            runOnUiThread(() -> {
                AppUpdater.paused = true; // no update question while a supplier holds the phone
                try { startLockTask(); } catch (Exception ignored) { }
            });
        }

        @JavascriptInterface
        public void unpinApp() {
            runOnUiThread(() -> {
                AppUpdater.paused = false;
                try { stopLockTask(); } catch (Exception ignored) { }
            });
        }

        @JavascriptInterface
        public void shareText(String text) {
            Intent send = new Intent(Intent.ACTION_SEND);
            send.setType("text/plain");
            send.putExtra(Intent.EXTRA_TEXT, text);
            Intent chooser = Intent.createChooser(send, "Send order list");
            chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(chooser);
        }

        @JavascriptInterface
        public void copyText(String text) {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("Stockbook", text));
        }

        /** Print a PDF (e.g. a return list) with Android's print screen: any printer, or "Save as PDF". */
        @JavascriptInterface
        public void printPdf(String base64, String filename) {
            final byte[] data = Base64.decode(base64, Base64.DEFAULT);
            final String job = filename.replaceAll("\\.pdf$", "");
            runOnUiThread(() -> {
                try {
                    PrintManager pm = (PrintManager) getSystemService(Context.PRINT_SERVICE);
                    pm.print(job, new PrintDocumentAdapter() {
                        @Override
                        public void onLayout(PrintAttributes oldAttr, PrintAttributes newAttr, CancellationSignal cancel,
                                             LayoutResultCallback cb, Bundle extras) {
                            if (cancel.isCanceled()) { cb.onLayoutCancelled(); return; }
                            cb.onLayoutFinished(new PrintDocumentInfo.Builder(job + ".pdf")
                                    .setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT).build(), true);
                        }

                        @Override
                        public void onWrite(PageRange[] pages, ParcelFileDescriptor dest, CancellationSignal cancel, WriteResultCallback cb) {
                            try (FileOutputStream out = new FileOutputStream(dest.getFileDescriptor())) {
                                out.write(data);
                                cb.onWriteFinished(new PageRange[]{PageRange.ALL_PAGES});
                            } catch (Exception e) {
                                cb.onWriteFailed(e.getMessage());
                            }
                        }
                    }, null);
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "Couldn't print: " + e.getMessage(), Toast.LENGTH_LONG).show();
                }
            });
        }

        @JavascriptInterface
        public void saveFile(String base64, String filename, String mime) {
            try {
                String safe = filename.replaceAll("[^A-Za-z0-9._-]", "_");
                File out = new File(getCacheDir(), safe);
                try (FileOutputStream fos = new FileOutputStream(out)) {
                    fos.write(Base64.decode(base64, Base64.DEFAULT));
                }
                Uri uri = FileProvider.getUriForFile(MainActivity.this, getPackageName() + ".files", out);
                Intent view = new Intent(Intent.ACTION_VIEW);
                view.setDataAndType(uri, mime);
                view.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(Intent.createChooser(view, "Open " + safe).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "Couldn't open the file: " + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        }

        /**
         * Saves a file straight into the phone's Download/Stockbook folder (no "Open with" screen).
         * Returns where it was saved ("Download/Stockbook/name.pdf"), "permission" when Android 9 or
         * older first has to allow storage, or "" when it failed.
         */
        @JavascriptInterface
        public String downloadFile(String base64, String filename, String mime) {
            try {
                byte[] data = Base64.decode(base64, Base64.DEFAULT);
                String safe = filename.replaceAll("[^A-Za-z0-9._-]", "_");
                String where;
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentResolver resolver = getContentResolver();
                    ContentValues v = new ContentValues();
                    v.put(MediaStore.MediaColumns.DISPLAY_NAME, safe);
                    v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
                    v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Stockbook");
                    v.put(MediaStore.MediaColumns.IS_PENDING, 1);
                    Uri uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                    if (uri == null) throw new Exception("no space in Downloads");
                    try (OutputStream os = resolver.openOutputStream(uri)) {
                        os.write(data);
                    }
                    v.clear();
                    v.put(MediaStore.MediaColumns.IS_PENDING, 0);
                    resolver.update(uri, v, null, null);
                    String name = safe;
                    try (Cursor c = resolver.query(uri, new String[]{MediaStore.MediaColumns.DISPLAY_NAME}, null, null, null)) {
                        if (c != null && c.moveToFirst()) name = c.getString(0);
                    }
                    where = "Download/Stockbook/" + name;
                } else {
                    if (checkSelfPermission(android.Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
                        runOnUiThread(() -> requestPermissions(new String[]{android.Manifest.permission.WRITE_EXTERNAL_STORAGE}, REQ_STORAGE));
                        return "permission";
                    }
                    File dir = new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "Stockbook");
                    if (!dir.exists() && !dir.mkdirs()) throw new Exception("cannot make the Download/Stockbook folder");
                    int dot = safe.lastIndexOf('.');
                    String base = dot > 0 ? safe.substring(0, dot) : safe, ext = dot > 0 ? safe.substring(dot) : "";
                    File out = new File(dir, safe);
                    for (int n = 1; out.exists(); n++) out = new File(dir, base + " (" + n + ")" + ext);
                    try (FileOutputStream fos = new FileOutputStream(out)) {
                        fos.write(data);
                    }
                    MediaScannerConnection.scanFile(MainActivity.this, new String[]{out.getAbsolutePath()}, new String[]{mime}, null);
                    where = "Download/Stockbook/" + out.getName();
                }
                final String shown = where;
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "Saved to " + shown, Toast.LENGTH_LONG).show());
                return where;
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "Couldn't save the file: " + e.getMessage(), Toast.LENGTH_LONG).show());
                return "";
            }
        }

        /** "Check for app update" in Settings: always answers (newest / update dialog). */
        @JavascriptInterface
        public void checkForUpdate() {
            runOnUiThread(() -> updater.check(true));
        }

        @JavascriptInterface
        public boolean isNightMode() {
            return phoneNight();
        }

        @JavascriptInterface
        public void setDarkBars(final boolean dark) {
            runOnUiThread(() -> setBars(dark));
        }

        @JavascriptInterface
        public String appVersion() {
            return updater.installedName();
        }

        /** Opens the phone's barcode scanner (Google Play services); answers window.__stockbookBarcode(code). */
        @JavascriptInterface
        public void scanBarcode() {
            runOnUiThread(() -> {
                try {
                    GmsBarcodeScannerOptions options = new GmsBarcodeScannerOptions.Builder()
                            .setBarcodeFormats(Barcode.FORMAT_ALL_FORMATS).build();
                    GmsBarcodeScanner scanner = GmsBarcodeScanning.getClient(MainActivity.this, options);
                    scanner.startScan()
                            .addOnSuccessListener(b -> callJs("__stockbookBarcode", b.getRawValue()))
                            .addOnCanceledListener(() -> callJs("__stockbookBarcode", null))
                            .addOnFailureListener(e -> {
                                Toast.makeText(MainActivity.this, "Scanner not ready yet - try again in a minute", Toast.LENGTH_LONG).show();
                                callJs("__stockbookBarcode", null);
                            });
                } catch (Exception e) {
                    callJs("__stockbookBarcode", null);
                }
            });
        }

        /** Phone voice typing; lang e.g. "en-IN" or "hi-IN". Answers window.__stockbookVoice(text). */
        @JavascriptInterface
        public void voiceInput(String lang) {
            runOnUiThread(() -> {
                Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang == null || lang.isEmpty() ? "en-IN" : lang);
                i.putExtra(RecognizerIntent.EXTRA_PROMPT, "Say the medicine name");
                i.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
                try {
                    startActivityForResult(i, REQ_VOICE);
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, "Voice typing is not available on this phone", Toast.LENGTH_LONG).show();
                    callJs("__stockbookVoice", "");
                }
            });
        }

        /** Opens the phone's contact list to pick a number; answers window.__stockbookContact(json or null). */
        @JavascriptInterface
        public void pickContact() {
            runOnUiThread(() -> {
                Intent i = new Intent(Intent.ACTION_PICK, ContactsContract.CommonDataKinds.Phone.CONTENT_URI);
                try {
                    startActivityForResult(i, REQ_CONTACT);
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, "No contacts app on this phone", Toast.LENGTH_LONG).show();
                    callJs("__stockbookContact", null);
                }
            });
        }

        @JavascriptInterface
        public void notify(String title, String text) {
            Alerts.show(MainActivity.this, title, text);
        }

        @JavascriptInterface
        public void requestNotifications() {
            runOnUiThread(() -> {
                Alerts.ensureChannel(MainActivity.this);
                if (Build.VERSION.SDK_INT >= 33
                        && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                    requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_NOTIFY);
                }
            });
        }

        /** Morning shloka: the coming days' notes ([{date,title,text}]); "[]" turns it off. */
        @JavascriptInterface
        public void setMorningNotes(String notesJson, int hour, int minute) {
            try {
                MorningWorker.save(MainActivity.this, notesJson, hour, minute);
            } catch (Exception ignored) {
            }
        }

        /** Share a picture (shloka / festival greeting) to WhatsApp status or any app. */
        @JavascriptInterface
        public void shareImage(String base64, String filename, String text) {
            try {
                String safe = filename.replaceAll("[^A-Za-z0-9._-]", "_");
                File out = new File(getCacheDir(), safe);
                try (FileOutputStream fos = new FileOutputStream(out)) {
                    fos.write(Base64.decode(base64, Base64.DEFAULT));
                }
                Uri uri = FileProvider.getUriForFile(MainActivity.this, getPackageName() + ".files", out);
                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType("image/png");
                send.putExtra(Intent.EXTRA_STREAM, uri);
                if (text != null && !text.isEmpty()) send.putExtra(Intent.EXTRA_TEXT, text);
                send.setClipData(ClipData.newRawUri("", uri));
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                Intent chooser = Intent.createChooser(send, "Share picture");
                chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                startActivity(chooser);
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "Couldn't share the picture: " + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        }

        /** Share any file (e.g. the Features brochure PDF) through the phone's share screen. */
        @JavascriptInterface
        public void shareFile(String base64, String filename, String mime, String text) {
            try {
                String safe = filename.replaceAll("[^A-Za-z0-9._-]", "_");
                File out = new File(getCacheDir(), safe);
                try (FileOutputStream fos = new FileOutputStream(out)) {
                    fos.write(Base64.decode(base64, Base64.DEFAULT));
                }
                Uri uri = FileProvider.getUriForFile(MainActivity.this, getPackageName() + ".files", out);
                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType(mime == null || mime.isEmpty() ? "application/octet-stream" : mime);
                send.putExtra(Intent.EXTRA_STREAM, uri);
                if (text != null && !text.isEmpty()) send.putExtra(Intent.EXTRA_TEXT, text);
                send.setClipData(ClipData.newRawUri("", uri));
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                Intent chooser = Intent.createChooser(send, "Share");
                chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                startActivity(chooser);
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "Couldn't share the file: " + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        }

        /** Admins: keep checking for URGENT items every ~15 minutes, even when the app is closed. */
        @JavascriptInterface
        public void setBackgroundAlerts(boolean on) {
            runOnUiThread(() -> {
                String server = prefs().getString(KEY_URL, null);
                String cookie = null;
                try {
                    if (server != null) cookie = CookieManager.getInstance().getCookie(server);
                } catch (Exception ignored) {
                }
                SharedPreferences.Editor ed = prefs().edit();
                boolean enable = on && cookie != null && !cookie.isEmpty();
                if (enable && !cookie.equals(prefs().getString(FeedWorker.KEY_COOKIE, ""))) {
                    ed.remove(FeedWorker.KEY_ME); // someone else may have logged in
                }
                ed.putBoolean(FeedWorker.KEY_ON, enable);
                if (enable) ed.putString(FeedWorker.KEY_COOKIE, cookie);
                else ed.remove(FeedWorker.KEY_COOKIE);
                ed.apply();
                try {
                    FeedWorker.schedule(MainActivity.this, enable);
                } catch (Exception ignored) {
                }
            });
        }

        @JavascriptInterface
        public void changeServer() {
            runOnUiThread(() -> showSetup(null));
        }
    }

    /** App version for the user agent, without needing generated BuildConfig. */
    static class BuildConfigHolder {
        static String version(Context c) {
            try {
                return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
            } catch (Exception e) {
                return "1";
            }
        }
    }
}
