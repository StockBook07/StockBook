package com.stockbook.app;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;

import androidx.annotation.NonNull;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

/**
 * Morning shloka: once a day (from the set hour until noon) shows that day's Gita shloka and
 * health tip, or the festival greeting. The web app hands over the coming weeks' notes in
 * advance, so this works offline and without opening the app.
 */
public class MorningWorker extends Worker {
    static final String WORK = "stockbook-morning-shloka";
    static final String CHANNEL = "daily_shloka";
    static final String KEY_NOTES = "morning_notes";
    static final String KEY_HOUR = "morning_hour";
    static final String KEY_MINUTE = "morning_minute";
    static final String KEY_SHOWN = "morning_shown";

    public MorningWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("stockbook", Context.MODE_PRIVATE);
    }

    /** notesJson: [{date:"YYYY-MM-DD", title, text}], "[]" turns it off. */
    static void save(Context c, String notesJson, int hour, int minute) {
        boolean on;
        try {
            on = new JSONArray(notesJson).length() > 0;
        } catch (Exception e) {
            on = false;
        }
        prefs(c).edit().putString(KEY_NOTES, on ? notesJson : "[]").putInt(KEY_HOUR, hour).putInt(KEY_MINUTE, minute).apply();
        WorkManager wm = WorkManager.getInstance(c);
        if (!on) {
            wm.cancelUniqueWork(WORK);
            return;
        }
        ensureChannel(c);
        PeriodicWorkRequest req = new PeriodicWorkRequest.Builder(MorningWorker.class, 15, TimeUnit.MINUTES).build();
        wm.enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, req);
    }

    static void ensureChannel(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm == null || nm.getNotificationChannel(CHANNEL) != null) return;
        NotificationChannel ch = new NotificationChannel(CHANNEL, "Shloka of the day", NotificationManager.IMPORTANCE_DEFAULT);
        ch.setDescription("Morning Bhagavad Gita shloka, health tip and festival greetings");
        nm.createNotificationChannel(ch);
    }

    @NonNull
    @Override
    public Result doWork() {
        Context c = getApplicationContext();
        SharedPreferences p = prefs(c);
        try {
            Calendar now = Calendar.getInstance();
            int mins = now.get(Calendar.HOUR_OF_DAY) * 60 + now.get(Calendar.MINUTE);
            int from = p.getInt(KEY_HOUR, 8) * 60 + p.getInt(KEY_MINUTE, 0);
            if (mins < from || mins >= 12 * 60) return Result.success();
            String today = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
            if (today.equals(p.getString(KEY_SHOWN, ""))) return Result.success();
            JSONArray notes = new JSONArray(p.getString(KEY_NOTES, "[]"));
            for (int i = 0; i < notes.length(); i++) {
                JSONObject n = notes.getJSONObject(i);
                if (!today.equals(n.optString("date"))) continue;
                if (show(c, n.optString("title"), n.optString("text"))) p.edit().putString(KEY_SHOWN, today).apply();
                break;
            }
        } catch (Exception ignored) {
            // bad notes: try again next time
        }
        return Result.success();
    }

    static boolean show(Context c, String title, String text) {
        try {
            NotificationManagerCompat nm = NotificationManagerCompat.from(c);
            if (!nm.areNotificationsEnabled()) return false;
            ensureChannel(c);
            Intent open = new Intent(c, MainActivity.class);
            open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
            PendingIntent pi = PendingIntent.getActivity(c, 7, open, flags);
            String first = text.contains("\n") ? text.substring(0, text.indexOf('\n')) : text;
            NotificationCompat.Builder b = new NotificationCompat.Builder(c, CHANNEL)
                    .setSmallIcon(android.R.drawable.star_on)
                    .setColor(0xFF0F766E)
                    .setContentTitle(title)
                    .setContentText(first)
                    .setStyle(new NotificationCompat.BigTextStyle().bigText(text))
                    .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                    .setAutoCancel(true)
                    .setContentIntent(pi);
            nm.notify(7007, b.build());
            return true;
        } catch (SecurityException e) {
            return false;
        }
    }
}
