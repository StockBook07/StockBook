package com.stockbook.app;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.NonNull;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.Constraints;
import androidx.work.NetworkType;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.util.concurrent.TimeUnit;

/**
 * For admins: every ~15 minutes, even when the app is closed, asks the Stockbook server
 * for items noted since the last check and shows a notification for URGENT ones.
 */
public class FeedWorker extends Worker {
    static final String WORK = "stockbook-urgent-check";
    static final String KEY_ON = "alerts_on";
    static final String KEY_COOKIE = "alerts_cookie";
    static final String KEY_SINCE = "alerts_since";
    static final String KEY_ME = "alerts_me";

    public FeedWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    static void schedule(Context c, boolean on) {
        WorkManager wm = WorkManager.getInstance(c);
        if (!on) {
            wm.cancelUniqueWork(WORK);
            return;
        }
        Constraints net = new Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build();
        PeriodicWorkRequest req = new PeriodicWorkRequest.Builder(FeedWorker.class, 15, TimeUnit.MINUTES)
                .setConstraints(net).build();
        wm.enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, req);
    }

    @NonNull
    @Override
    public Result doWork() {
        Context c = getApplicationContext();
        SharedPreferences p = c.getSharedPreferences("stockbook", Context.MODE_PRIVATE);
        String server = p.getString("server_url", null);
        String cookie = p.getString(KEY_COOKIE, null);
        if (!p.getBoolean(KEY_ON, false) || server == null || cookie == null) return Result.success();
        if (MainActivity.visible) return Result.success(); // the open app shows alerts itself
        try {
            String me = p.getString(KEY_ME, null);
            if (me == null) {
                me = new JSONObject(get(server + "/api/auth/me", cookie)).optString("id", "");
                p.edit().putString(KEY_ME, me).apply();
            }
            String since = p.getString(KEY_SINCE, null);
            String url = server + "/api/logs/feed" + (since != null ? "?since=" + URLEncoder.encode(since, "UTF-8") : "");
            JSONObject feed = new JSONObject(get(url, cookie));
            p.edit().putString(KEY_SINCE, feed.optString("now", since)).apply();
            if (since == null) return Result.success();
            JSONArray items = feed.optJSONArray("items");
            if (items == null) return Result.success();
            StringBuilder text = new StringBuilder();
            String first = null;
            int count = 0;
            for (int i = 0; i < items.length(); i++) {
                JSONObject it = items.getJSONObject(i);
                if (it.optInt("urgent", 0) == 0 || me.equals(it.optString("added_by_id"))) continue;
                String name = it.optString("medicine_name");
                if (first == null) first = name;
                count++;
                String qty = it.optString("quantity", "");
                if (text.length() > 0) text.append('\n');
                text.append(name).append(" (").append(qty.isEmpty() ? "—" : qty).append(") — ").append(it.optString("added_by_name"));
            }
            if (count > 0) Alerts.show(c, count == 1 ? "URGENT: " + first : count + " URGENT items", text.toString());
            return Result.success();
        } catch (HttpError e) {
            if (e.code == 401 || e.code == 403) p.edit().putBoolean(KEY_ON, false).apply(); // logged out
            return Result.success();
        } catch (Exception e) {
            return Result.success(); // try again next time
        }
    }

    static class HttpError extends Exception {
        final int code;

        HttpError(int code) {
            super("HTTP " + code);
            this.code = code;
        }
    }

    private static String get(String url, String cookie) throws Exception {
        HttpURLConnection con = (HttpURLConnection) new URL(url).openConnection();
        try {
            con.setConnectTimeout(20000);
            con.setReadTimeout(30000);
            con.setRequestProperty("Cookie", cookie);
            con.setRequestProperty("Accept", "application/json");
            int code = con.getResponseCode();
            if (code != 200) throw new HttpError(code);
            try (InputStream in = con.getInputStream()) {
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                return out.toString("UTF-8");
            }
        } finally {
            con.disconnect();
        }
    }
}
