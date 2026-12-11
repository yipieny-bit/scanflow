package app.scanflow.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.pdf.PdfDocument;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.media.MediaScannerConnection;
import android.provider.MediaStore;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * ScanFlow Android — scanner hors-ligne (photos → PDF) et point d'entrée de l'app.
 * Si une adresse de serveur est configurée, l'application complète (WebView) s'ouvre.
 */
public class MainActivity extends Activity {

    private static final int REQ_CAMERA = 1001;
    private static final int REQ_GALLERY = 1002;
    private static final int REQ_STORAGE = 1003;

    private final List<Uri> pages = new ArrayList<>();
    private final ExecutorService worker = Executors.newSingleThreadExecutor();

    private LinearLayout pagesContainer;
    private HorizontalScrollViewHolder scrollHolder;
    private View emptyState;
    private Button btnCreate;
    private Uri pendingCameraUri;

    /** Petit conteneur pour éviter un cast répété. */
    private static final class HorizontalScrollViewHolder {
        final android.widget.HorizontalScrollView view;

        HorizontalScrollViewHolder(android.widget.HorizontalScrollView view) {
            this.view = view;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        setContentView(R.layout.activity_main);
        PdfTools.init(this);
        pagesContainer = findViewById(R.id.pages_container);
        emptyState = findViewById(R.id.empty_state);
        btnCreate = findViewById(R.id.btn_create);
        scrollHolder = new HorizontalScrollViewHolder(findViewById(R.id.pages_scroll));

        findViewById(R.id.btn_camera).setOnClickListener(v -> takePhoto());
        findViewById(R.id.btn_gallery).setOnClickListener(v -> pickImages());
        View btnServer = findViewById(R.id.btn_server);
        btnServer.setOnClickListener(v -> {
            if (Prefs.hasServer(this)) {
                startActivity(new Intent(this, WebAppActivity.class));
            } else {
                startActivity(new Intent(this, SetupActivity.class));
            }
        });
        // Appui long : configuration / changement d'adresse du serveur
        btnServer.setOnLongClickListener(v -> {
            toast(getString(R.string.server_longpress));
            startActivity(new Intent(this, SetupActivity.class));
            return true;
        });
        btnCreate.setOnClickListener(v -> createPdf());
        findViewById(R.id.btn_convert).setOnClickListener(v ->
                startActivity(new Intent(this, ConvertActivity.class)));

        renderPages();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        worker.shutdownNow();
    }

    /* ------------------------------------------------------------------ UI */

    @Override
    protected void onResume() {
        super.onResume();
        Button btnServer = findViewById(R.id.btn_server);
        if (btnServer != null) {
            btnServer.setText(Prefs.hasServer(this) ? R.string.btn_server_open : R.string.btn_server);
        }
    }

    private void renderPages() {
        pagesContainer.removeAllViews();
        emptyState.setVisibility(pages.isEmpty() ? View.VISIBLE : View.GONE);
        scrollHolder.view.setVisibility(pages.isEmpty() ? View.GONE : View.VISIBLE);
        btnCreate.setEnabled(!pages.isEmpty());
        btnCreate.setAlpha(pages.isEmpty() ? 0.5f : 1f);

        for (int i = 0; i < pages.size(); i++) {
            pagesContainer.addView(buildThumb(pages.get(i), i));
        }
    }

    private View buildThumb(Uri uri, int index) {
        FrameLayout frame = new FrameLayout(this);
        LinearLayout.LayoutParams frameParams = new LinearLayout.LayoutParams(dp(112), dp(160));
        frameParams.setMargins(0, 0, dp(10), 0);
        frame.setLayoutParams(frameParams);
        frame.setBackgroundResource(R.drawable.bg_thumb);

        ImageView image = new ImageView(this);
        image.setLayoutParams(new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        image.setScaleType(ImageView.ScaleType.CENTER_CROP);
        image.setPadding(dp(4), dp(4), dp(4), dp(4));
        frame.addView(image);

        TextView badge = new TextView(this);
        badge.setText(String.valueOf(index + 1));
        badge.setTextSize(11);
        badge.setTextColor(Color.WHITE);
        badge.setGravity(Gravity.CENTER);
        badge.setBackgroundColor(0xCC0B1220);
        FrameLayout.LayoutParams badgeParams = new FrameLayout.LayoutParams(dp(22), dp(22));
        badgeParams.setMargins(dp(8), dp(8), 0, 0);
        badge.setLayoutParams(badgeParams);
        frame.addView(badge);

        TextView remove = new TextView(this);
        remove.setText("✕");
        remove.setTextSize(13);
        remove.setTextColor(Color.WHITE);
        remove.setGravity(Gravity.CENTER);
        remove.setBackgroundColor(0xCCBA1A1A);
        FrameLayout.LayoutParams removeParams = new FrameLayout.LayoutParams(dp(24), dp(24));
        removeParams.gravity = Gravity.END | Gravity.TOP;
        removeParams.setMargins(0, dp(8), dp(8), 0);
        remove.setLayoutParams(removeParams);
        remove.setOnClickListener(v -> {
            pages.remove(uri);
            renderPages();
        });
        frame.addView(remove);

        worker.execute(() -> {
            Bitmap bitmap = decodeThumb(uri);
            if (bitmap != null) {
                runOnUiThread(() -> image.setImageBitmap(bitmap));
            }
        });
        return frame;
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    /* --------------------------------------------------------------- images */

    private Uri captureUri() {
        File dir = new File(getCacheDir(), "captures");
        if (!dir.exists() && !dir.mkdirs()) {
            return null;
        }
        File file = new File(dir, "photo-" + System.currentTimeMillis() + ".jpg");
        return FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", file);
    }

    private void takePhoto() {
        Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        if (intent.resolveActivity(getPackageManager()) == null) {
            toast("Aucun appareil photo disponible");
            return;
        }
        pendingCameraUri = captureUri();
        if (pendingCameraUri == null) {
            toast("Stockage indisponible");
            return;
        }
        intent.putExtra(MediaStore.EXTRA_OUTPUT, pendingCameraUri);
        intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivityForResult(intent, REQ_CAMERA);
        } catch (ActivityNotFoundException error) {
            toast("Appareil photo indisponible");
        }
    }

    private void pickImages() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("image/*");
        intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        try {
            startActivityForResult(intent, REQ_GALLERY);
        } catch (ActivityNotFoundException error) {
            toast("Aucun sélecteur d'images");
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (resultCode != RESULT_OK) {
            return;
        }
        if (requestCode == REQ_CAMERA) {
            if (pendingCameraUri != null) {
                pages.add(pendingCameraUri);
                pendingCameraUri = null;
                renderPages();
            }
        } else if (requestCode == REQ_GALLERY && data != null) {
            if (data.getClipData() != null) {
                int count = data.getClipData().getItemCount();
                for (int i = 0; i < count; i++) {
                    pages.add(data.getClipData().getItemAt(i).getUri());
                }
            } else if (data.getData() != null) {
                pages.add(data.getData());
            }
            renderPages();
        }
    }

    /* ------------------------------------------------------------------ PDF */

    private void createPdf() {
        if (pages.isEmpty()) {
            return;
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q
                && checkSelfPermission(android.Manifest.permission.WRITE_EXTERNAL_STORAGE)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(
                    new String[]{android.Manifest.permission.WRITE_EXTERNAL_STORAGE},
                    REQ_STORAGE);
            return;
        }
        btnCreate.setEnabled(false);
        btnCreate.setText("Création…");
        final List<Uri> snapshot = new ArrayList<>(pages);

        worker.execute(() -> {
            try {
                File pdf = buildPdf(snapshot);
                copyToDownloads(pdf);
                runOnUiThread(() -> {
                    btnCreate.setEnabled(true);
                    btnCreate.setText(R.string.btn_create_pdf);
                    showPdfReady(pdf);
                });
            } catch (Exception error) {
                runOnUiThread(() -> {
                    btnCreate.setEnabled(true);
                    btnCreate.setText(R.string.btn_create_pdf);
                    toast(getString(R.string.pdf_error) + " : " + error.getMessage());
                });
            }
        });
    }

    private File buildPdf(List<Uri> sources) throws Exception {
        PdfDocument document = new PdfDocument();
        Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG);
        int pageWidth = 595;   // A4 en points
        int pageHeight = 842;
        int index = 0;

        for (Uri uri : sources) {
            Bitmap bitmap = decodeForPdf(uri);
            if (bitmap == null) {
                continue;
            }
            PdfDocument.PageInfo info =
                    new PdfDocument.PageInfo.Builder(pageWidth, pageHeight, ++index).create();
            PdfDocument.Page page = document.startPage(info);
            Canvas canvas = page.getCanvas();
            canvas.drawColor(Color.WHITE);

            float scale = Math.min((float) pageWidth / bitmap.getWidth(),
                    (float) pageHeight / bitmap.getHeight());
            float drawWidth = bitmap.getWidth() * scale;
            float drawHeight = bitmap.getHeight() * scale;
            Rect src = new Rect(0, 0, bitmap.getWidth(), bitmap.getHeight());
            RectF dst = new RectF((pageWidth - drawWidth) / 2f, (pageHeight - drawHeight) / 2f,
                    (pageWidth + drawWidth) / 2f, (pageHeight + drawHeight) / 2f);
            canvas.drawBitmap(bitmap, src, dst, paint);
            document.finishPage(page);
            bitmap.recycle();
        }

        if (index == 0) {
            document.close();
            throw new IllegalStateException("aucune image lisible");
        }

        File dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
        if (dir == null) {
            dir = new File(getFilesDir(), "Download");
        }
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IllegalStateException("stockage indisponible");
        }
        String name = "scan-" + new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.FRANCE)
                .format(new Date()) + ".pdf";
        File file = new File(dir, name);
        try (OutputStream out = new FileOutputStream(file)) {
            document.writeTo(out);
        } finally {
            document.close();
        }
        return file;
    }

    private void copyToDownloads(File pdf) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            try {
                ContentValues values = new ContentValues();
                values.put(MediaStore.MediaColumns.DISPLAY_NAME, pdf.getName());
                values.put(MediaStore.MediaColumns.MIME_TYPE, "application/pdf");
                values.put(MediaStore.MediaColumns.RELATIVE_PATH,
                        Environment.DIRECTORY_DOWNLOADS + "/ScanFlow");
                ContentResolver resolver = getContentResolver();
                Uri target = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (target != null) {
                    try (OutputStream out = resolver.openOutputStream(target);
                         java.io.InputStream in = new java.io.FileInputStream(pdf)) {
                        if (out != null) {
                            byte[] buffer = new byte[8192];
                            int read;
                            while ((read = in.read(buffer)) > 0) {
                                out.write(buffer, 0, read);
                            }
                        }
                    }
                }
                MediaScannerConnection.scanFile(this,
                        new String[]{pdf.getAbsolutePath()}, new String[]{"application/pdf"}, null);
            } catch (Exception ignored) {
                // le fichier reste disponible dans le dossier privé de l'app
            }
        } else {
            try {
                File publicDir = new File(
                        Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                        "ScanFlow");
                if (publicDir.exists() || publicDir.mkdirs()) {
                    File target = new File(publicDir, pdf.getName());
                    try (java.io.InputStream in = new java.io.FileInputStream(pdf);
                         OutputStream out = new FileOutputStream(target)) {
                        byte[] buffer = new byte[8192];
                        int read;
                        while ((read = in.read(buffer)) > 0) {
                            out.write(buffer, 0, read);
                        }
                    }
                    MediaScannerConnection.scanFile(this,
                            new String[]{target.getAbsolutePath()},
                            new String[]{"application/pdf"}, null);
                }
            } catch (Exception ignored) {
                // le fichier reste disponible dans le dossier privé de l'app
            }
        }
    }

    private void showPdfReady(File pdf) {
        Uri shareUri = FileProvider.getUriForFile(this,
                getPackageName() + ".fileprovider", pdf);
        new AlertDialog.Builder(this)
                .setTitle("PDF prêt")
                .setMessage(pdf.getName() + "\n\nEnregistré dans Téléchargements/ScanFlow")
                .setPositiveButton(R.string.open_pdf, (dialog, which) -> openPdf(shareUri))
                .setNeutralButton(R.string.share_pdf, (dialog, which) -> sharePdf(shareUri))
                .setNegativeButton("Fermer", null)
                .show();
    }

    private void openPdf(Uri uri) {
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(uri, "application/pdf");
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            startActivity(intent);
        } catch (ActivityNotFoundException error) {
            toast("Aucune application PDF : le fichier est dans Téléchargements");
        }
    }

    private void sharePdf(Uri uri) {
        Intent intent = new Intent(Intent.ACTION_SEND);
        intent.setType("application/pdf");
        intent.putExtra(Intent.EXTRA_STREAM, uri);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivity(Intent.createChooser(intent, getString(R.string.share_pdf)));
    }

    /* -------------------------------------------------------------- bitmaps */

    private Bitmap decodeThumb(Uri uri) {
        return decode(uri, 400);
    }

    private Bitmap decodeForPdf(Uri uri) {
        return decode(uri, 2400);
    }

    private Bitmap decode(Uri uri, int maxSize) {
        try {
            ContentResolver resolver = getContentResolver();
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            try (java.io.InputStream in = resolver.openInputStream(uri)) {
                BitmapFactory.decodeStream(in, null, bounds);
            }
            int sample = 1;
            int longest = Math.max(bounds.outWidth, bounds.outHeight);
            while (longest / sample > maxSize) {
                sample *= 2;
            }
            BitmapFactory.Options options = new BitmapFactory.Options();
            options.inSampleSize = sample;
            try (java.io.InputStream in = resolver.openInputStream(uri)) {
                return BitmapFactory.decodeStream(in, null, options);
            }
        } catch (Exception error) {
            return null;
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions,
                                           int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_STORAGE) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                createPdf();
            } else {
                toast(getString(R.string.storage_needed));
            }
        }
    }
}
