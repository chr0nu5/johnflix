package org.johnflix.tv;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;
import org.json.JSONTokener;
import java.io.*;
import java.net.*;
import java.security.KeyStore;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import static java.nio.charset.StandardCharsets.UTF_8;

// Confined to the activity's serial network executor. Never forward bearer tokens to artwork or media hosts.
final class Service {
    private static final String KEY = "johnflix.session";
    private final SharedPreferences store;
    private final String origin;
    private String access, refresh;

    Service(Context context, String origin) {
        store = context.getSharedPreferences("cinema", Context.MODE_PRIVATE);
        this.origin = Catalog.origin(origin, BuildConfig.DEBUG);
    }

    static class Expired extends IOException {}
    static class Failure extends IOException {
        final int status;
        Failure(int status) { this.status = status; }
    }

    private Cipher cipher(byte[] iv) throws Exception {
        KeyStore keys = KeyStore.getInstance("AndroidKeyStore");
        keys.load(null);
        if (!keys.containsAlias(KEY)) {
            KeyGenerator generator = KeyGenerator.getInstance("AES", "AndroidKeyStore");
            generator.init(new KeyGenParameterSpec.Builder(KEY,
                    KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            generator.generateKey();
        }
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        if (iv == null) c.init(Cipher.ENCRYPT_MODE, keys.getKey(KEY, null));
        else c.init(Cipher.DECRYPT_MODE, keys.getKey(KEY, null), new GCMParameterSpec(128, iv));
        c.updateAAD(origin.getBytes(UTF_8));
        return c;
    }

    boolean restore() {
        if (!origin.equals(store.getString("origin", "")) || !store.contains("session")) return false;
        try {
            Cipher c = cipher(Base64.decode(store.getString("iv", ""), Base64.NO_WRAP));
            JSONObject json = new JSONObject(new String(c.doFinal(
                    Base64.decode(store.getString("session", ""), Base64.NO_WRAP)), UTF_8));
            access = json.getString("access");
            refresh = json.getString("refresh");
            return true;
        } catch (Exception e) { logout(); return false; }
    }

    void logout() {
        access = refresh = null;
        store.edit().remove("session").remove("iv").apply();
    }

    private void save(JSONObject pair) throws Exception {
        String newAccess = pair.getString("access");
        String newRefresh = pair.has("refresh") ? pair.getString("refresh") : refresh;
        if (newRefresh == null) throw new Expired();
        Cipher c = cipher(null);
        byte[] data = c.doFinal(new JSONObject().put("access", newAccess).put("refresh", newRefresh)
                .toString().getBytes(UTF_8));
        if (!store.edit().putString("origin", origin).putString("iv", Base64.encodeToString(c.getIV(), Base64.NO_WRAP))
                .putString("session", Base64.encodeToString(data, Base64.NO_WRAP)).commit()) throw new IOException();
        access = newAccess;
        refresh = newRefresh;
    }

    void login(String name, String password) throws Exception {
        save((JSONObject) send("/auth/login/", new JSONObject().put("username", name).put("password", password), null));
    }

    Object get(String path) throws Exception { return request(path, null); }

    Object request(String path, JSONObject body) throws Exception {
        if (access == null) throw new Expired();
        try { return send(path, body, access); }
        catch (Failure error) { if (error.status != 401) throw error; }
        try {
            save((JSONObject) send("/auth/refresh/", new JSONObject().put("refresh", refresh), null));
        } catch (Failure error) {
            if (error.status >= 400 && error.status <= 403) { logout(); throw new Expired(); }
            throw error;
        }
        return send(path, body, access);
    }

    private Object send(String path, JSONObject body, String token) throws Exception {
        if (!path.startsWith("/")) throw new IllegalArgumentException();
        HttpURLConnection c = (HttpURLConnection) new URL(origin + path).openConnection();
        try {
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(10000);
            c.setReadTimeout(18000);
            c.setUseCaches(false);
            c.setRequestProperty("Accept", "application/json");
            if (token != null) c.setRequestProperty("Authorization", "Bearer " + token);
            if (body != null) {
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json");
                try (OutputStream out = c.getOutputStream()) { out.write(body.toString().getBytes(UTF_8)); }
            }
            int status = c.getResponseCode();
            if (status < 200 || status >= 300) throw new Failure(status);
            if (status == 204) return new JSONObject();
            try (Reader r = new InputStreamReader(c.getInputStream(), UTF_8)) {
                StringBuilder s = new StringBuilder();
                char[] chunk = new char[8192];
                for (int n; (n = r.read(chunk)) != -1;) {
                    if (s.length() + n > 8388608) throw new IOException();
                    s.append(chunk, 0, n);
                }
                return s.length() == 0 ? new JSONObject() : new JSONTokener(s.toString()).nextValue();
            }
        } finally { c.disconnect(); }
    }
}
