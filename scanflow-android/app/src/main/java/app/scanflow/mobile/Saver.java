package app.scanflow.mobile;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Enregistrement des fichiers produits dans le dossier public
 * « Téléchargements/ScanFlow » (visible dans l'explorateur de fichiers).
 */
public final class Saver {

    public static final String FOLDER = "ScanFlow";

    private Saver() {
    }

    /** Chemin public utilisable pour partager, quel que soit l'Android. */
    public static File targetFile(Context context, String name) throws Exception {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            // espace privé de l'app : sert de source pour l'insertion MediaStore
            File dir = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            if (dir == null) {
                dir = new File(context.getFilesDir(), "Download");
            }
            if (!dir.exists() && !dir.mkdirs()) {
                throw new IllegalStateException("stockage indisponible");
            }
            return new File(dir, name);
        }
        File dir = new File(
                Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                FOLDER);
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IllegalStateException("stockage indisponible");
        }
        return new File(dir, name);
    }

    /** Copie le fichier produit vers le dossier Téléchargements public. */
    public static void publish(Context context, File file, String mimeType) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            try {
                ContentValues values = new ContentValues();
                values.put(MediaStore.MediaColumns.DISPLAY_NAME, file.getName());
                values.put(MediaStore.MediaColumns.MIME_TYPE, mimeType);
                values.put(MediaStore.MediaColumns.RELATIVE_PATH,
                        Environment.DIRECTORY_DOWNLOADS + "/" + FOLDER);
                ContentResolver resolver = context.getContentResolver();
                Uri target = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (target != null) {
                    try (OutputStream out = resolver.openOutputStream(target);
                         InputStream in = new FileInputStream(file)) {
                        if (out != null) {
                            copy(in, out);
                        }
                    }
                }
            } catch (Exception ignored) {
                // le fichier reste disponible dans le dossier privé de l'app
            }
        } else {
            try {
                File publicDir = new File(
                        Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                        FOLDER);
                if (publicDir.exists() || publicDir.mkdirs()) {
                    File target = new File(publicDir, file.getName());
                    if (target.getAbsolutePath().equals(file.getAbsolutePath())) {
                        return;
                    }
                    try (InputStream in = new FileInputStream(file);
                         OutputStream out = new FileOutputStream(target)) {
                        copy(in, out);
                    }
                    android.media.MediaScannerConnection.scanFile(context,
                            new String[]{target.getAbsolutePath()}, new String[]{mimeType}, null);
                }
            } catch (Exception ignored) {
                // idem
            }
        }
    }

    public static void copy(InputStream in, OutputStream out) throws Exception {
        byte[] buffer = new byte[8192];
        int read;
        while ((read = in.read(buffer)) > 0) {
            out.write(buffer, 0, read);
        }
        out.flush();
    }

    /** Nom de fichier sûr (sans caractères interdits). */
    public static String baseName(String fileName) {
        if (fileName == null || fileName.isEmpty()) {
            return "scanflow";
        }
        int dot = fileName.lastIndexOf('.');
        String base = dot > 0 ? fileName.substring(0, dot) : fileName;
        return base.replaceAll("[^a-zA-Z0-9-_ ]", "_").trim();
    }

    public static String stamp() {
        return new java.text.SimpleDateFormat("yyyyMMdd-HHmmss", java.util.Locale.FRANCE)
                .format(new java.util.Date());
    }
}
