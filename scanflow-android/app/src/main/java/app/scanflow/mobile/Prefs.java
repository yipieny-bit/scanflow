package app.scanflow.mobile;

import android.content.Context;
import android.content.SharedPreferences;

/** Petite couche de préférences : adresse du serveur ScanFlow. */
public final class Prefs {

    private static final String FILE = "scanflow";
    private static final String KEY_URL = "server_url";

    private Prefs() {
    }

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(FILE, Context.MODE_PRIVATE);
    }

    public static String getServerUrl(Context context) {
        String value = prefs(context).getString(KEY_URL, "");
        return value == null ? "" : value.trim();
    }

    public static boolean hasServer(Context context) {
        return !getServerUrl(context).isEmpty();
    }

    public static void setServerUrl(Context context, String url) {
        String clean = normalize(url);
        prefs(context).edit().putString(KEY_URL, clean).apply();
    }

    public static void clearServer(Context context) {
        prefs(context).edit().remove(KEY_URL).apply();
    }

    /** Nettoie et valide une adresse : renvoie une chaîne vide si invalide. */
    public static String normalize(String url) {
        if (url == null) {
            return "";
        }
        String value = url.trim();
        if (value.isEmpty()) {
            return "";
        }
        if (!value.startsWith("http://") && !value.startsWith("https://")) {
            value = "https://" + value;
        }
        while (value.endsWith("/")) {
            value = value.substring(0, value.length() - 1);
        }
        return value;
    }

    public static boolean isValid(String url) {
        String value = normalize(url);
        return value.startsWith("http://") || value.startsWith("https://");
    }
}
