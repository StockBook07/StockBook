package com.stockbook.app;

import android.annotation.TargetApi;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.os.Build;
import android.os.CancellationSignal;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyPermanentlyInvalidatedException;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.spec.ECGenParameterSpec;

/**
 * Opening the app with the phone's fingerprint or face. A key made in the phone's secure hardware signs the
 * server's question; Android lets it sign once after each strong fingerprint / face check, and destroys it when
 * a new fingerprint or face is added to the phone. No password is kept here, and the key can't be copied out.
 * Only in the app whose resources turn it on (R.bool.quick_unlock). Android 9 or newer.
 */
final class QuickUnlock {
    private static final String ALIAS = "stockbook-quick-unlock";

    interface Answer {
        void done(String json);
    }

    private final Activity activity;
    private CancellationSignal asking;

    QuickUnlock(Activity activity) {
        this.activity = activity;
    }

    /** Is a strong fingerprint / face saved on this phone? */
    boolean available() {
        if (!activity.getResources().getBoolean(R.bool.quick_unlock) || Build.VERSION.SDK_INT < 28) return false;
        if (Build.VERSION.SDK_INT >= 30) {
            BiometricManager bm = activity.getSystemService(BiometricManager.class);
            return bm != null && bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS;
        }
        if (Build.VERSION.SDK_INT == 29) {
            BiometricManager bm = activity.getSystemService(BiometricManager.class);
            return bm != null && bm.canAuthenticate() == BiometricManager.BIOMETRIC_SUCCESS;
        }
        return activity.getPackageManager().hasSystemFeature(PackageManager.FEATURE_FINGERPRINT);
    }

    /** A new key (the old one is replaced), proven at once: {"public_key", "signature"} or {"error"}. */
    void create(String text, String title, Answer answer) {
        if (!available()) {
            fail(answer, "none");
            return;
        }
        try {
            KeyGenParameterSpec.Builder b = new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
                    .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
                    .setDigests(KeyProperties.DIGEST_SHA256)
                    .setUserAuthenticationRequired(true)
                    .setInvalidatedByBiometricEnrollment(true);
            if (Build.VERSION.SDK_INT >= 30) b.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG);
            KeyPairGenerator g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
            g.initialize(b.build());
            String pub = Base64.encodeToString(g.generateKeyPair().getPublic().getEncoded(), Base64.NO_WRAP);
            sign(text, title, pub, answer);
        } catch (Exception e) {
            fail(answer, "none");
        }
    }

    /** {"signature"} or {"error": "gone" (full login needed) / "cancel" / "busy" (too many tries) / "none"}. */
    void sign(String text, String title, Answer answer) {
        if (!available()) {
            fail(answer, "none");
            return;
        }
        sign(text, title, null, answer);
    }

    void forget() {
        try {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            ks.deleteEntry(ALIAS);
        } catch (Exception ignored) {
        }
    }

    @TargetApi(28)
    private void sign(String text, String title, String publicKey, Answer answer) {
        Signature s;
        try {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            PrivateKey key = (PrivateKey) ks.getKey(ALIAS, null);
            if (key == null) {
                fail(answer, "gone");
                return;
            }
            s = Signature.getInstance("SHA256withECDSA");
            s.initSign(key);
        } catch (KeyPermanentlyInvalidatedException e) { // a fingerprint or face was added on the phone
            forget();
            fail(answer, "gone");
            return;
        } catch (Exception e) {
            fail(answer, "gone");
            return;
        }
        if (asking != null) asking.cancel();
        asking = new CancellationSignal();
        BiometricPrompt.Builder b = new BiometricPrompt.Builder(activity)
                .setTitle(title == null || title.isEmpty() ? activity.getString(R.string.app_name) : title)
                .setNegativeButton("Use password", activity.getMainExecutor(), (d, w) -> fail(answer, "cancel"));
        if (Build.VERSION.SDK_INT >= 30) b.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG);
        b.build().authenticate(new BiometricPrompt.CryptoObject(s), asking, activity.getMainExecutor(),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                        try {
                            Signature ok = result.getCryptoObject().getSignature();
                            ok.update(text.getBytes(StandardCharsets.UTF_8));
                            JSONObject o = new JSONObject();
                            o.put("signature", Base64.encodeToString(ok.sign(), Base64.NO_WRAP));
                            if (publicKey != null) o.put("public_key", publicKey);
                            answer.done(o.toString());
                        } catch (Exception e) {
                            fail(answer, "gone");
                        }
                    }

                    @Override
                    public void onAuthenticationError(int code, CharSequence message) {
                        boolean locked = code == BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT
                                || code == BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT_PERMANENT;
                        fail(answer, locked ? "busy" : "cancel");
                    }
                });
    }

    private static void fail(Answer answer, String why) {
        try {
            answer.done(new JSONObject().put("error", why).toString());
        } catch (JSONException ignored) {
        }
    }
}
