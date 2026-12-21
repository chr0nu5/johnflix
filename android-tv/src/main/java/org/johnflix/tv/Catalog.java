package org.johnflix.tv;

import org.json.JSONArray;
import org.json.JSONObject;
import java.net.URI;
import java.util.*;

final class Catalog {
    private Catalog() {}

    static String origin(String raw, boolean debug) {
        URI uri = URI.create(raw.trim());
        String host = uri.getHost();
        boolean demo = debug && ("10.0.2.2".equals(host) || "127.0.0.1".equals(host))
                && "http".equals(uri.getScheme());
        if (host == null || uri.getPort() == 0 || (!"https".equals(uri.getScheme()) && !demo)
                || uri.getRawUserInfo() != null || uri.getRawFragment() != null
                || uri.getRawQuery() != null || uri.getPort() > 65535
                || (!uri.getRawPath().isEmpty() && !"/".equals(uri.getRawPath()))) throw new IllegalArgumentException();
        return uri.getScheme() + "://" + uri.getRawAuthority();
    }

    static String first(JSONObject obj, String... fields) {
        if (obj != null) for (String key : fields)
            if (obj.opt(key) instanceof String value && !value.trim().isEmpty()) return value;
        return "";
    }

    static String title(JSONObject obj) { return first(obj, "title", "name", "series"); }
    static String image(JSONObject obj) { return first(obj, "backdrop", "cover"); }
    static boolean episode(JSONObject obj) { return first(obj, "type").equals("episode"); }
    static boolean series(JSONObject obj) {
        String kind = first(obj, "type");
        return kind.equals("series") || kind.equals("media") || obj.optJSONObject("preview_episode") != null;
    }
    static String key(JSONObject obj) {
        String key = first(obj, "hash");
        if (!key.matches("[a-zA-Z0-9_-]{1,100}")) throw new IllegalArgumentException();
        return key;
    }
    static String next(JSONObject obj) {
        String next = first(obj.optJSONObject("next_episode"), "hash");
        return episode(obj) && !next.equals(first(obj, "hash")) && next.matches("[a-zA-Z0-9_-]+") ? next : "";
    }
    static long resume(JSONObject obj) {
        JSONObject progress = obj.optJSONObject("progress");
        double elapsed = progress == null ? obj.optDouble("current_time", 0) : progress.optDouble("time", 0);
        return elapsed > 0 && elapsed < obj.optDouble("duration", Double.MAX_VALUE) - 5 ?
                (long)(elapsed * 1000) : 0;
    }
    static String meta(JSONObject obj) {
        List<String> info = new ArrayList<>();
        String date = first(obj, "date");
        if (date.length() >= 4) info.add(date.substring(0, 4));
        JSONArray genres = obj.optJSONArray("genre");
        if (genres != null && genres.optJSONObject(0) != null) info.add(first(genres.optJSONObject(0), "name"));
        int minutes = (int)Math.ceil(obj.optDouble("duration", 0) / 60);
        if (minutes > 0) info.add((minutes >= 60 ? minutes / 60 + "h " : "") + minutes % 60 + "min");
        if (obj.optDouble("tmdb_rating", 0) > 0)
            info.add(String.format(Locale.US, "★ %.1f", obj.optDouble("tmdb_rating")));
        return String.join("    ·    ", info);
    }
    static List<JSONObject> list(Object data) {
        JSONArray items = data instanceof JSONObject obj ? obj.optJSONArray("results") : (JSONArray)data;
        List<JSONObject> result = new ArrayList<>();
        if (items != null) for (int i = 0; i < items.length(); i++)
            if (items.optJSONObject(i) != null) result.add(items.optJSONObject(i));
        return result;
    }
    static boolean more(Object data) {
        return data instanceof JSONObject page && (page.optBoolean("has_next") || !first(page, "next").isEmpty()
                || page.optInt("page", 1) < page.optInt("total_pages", 1));
    }
}
