package app.scanflow.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.view.View;
import android.widget.Button;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Écran « Convertir » : toutes les conversions sont faites dans le téléphone,
 * sans serveur ni connexion internet.
 *
 * PDF → Word (.docx), Texte (.txt), Markdown (.md), HTML (.html), PowerPoint (.pptx),
 *       Images (.png), découpage en pages, OCR (texte d'un scan ou d'une photo).
 */
public class ConvertActivity extends Activity {

    private static final int REQ_PDF = 3001;
    private static final int REQ_IMAGE = 3002;

    private final ExecutorService worker = Executors.newSingleThreadExecutor();

    private File source;
    private String sourceName = "";
    private boolean sourceIsPdf;

    private TextView sourceLabel;
    private TextView status;
    private ProgressBar progress;
    private final List<Button> actionButtons = new ArrayList<>();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_convert);
        PdfTools.init(this);

        sourceLabel = findViewById(R.id.source_label);
        status = findViewById(R.id.status);
        progress = findViewById(R.id.progress);

        findViewById(R.id.btn_back).setOnClickListener(v -> finish());
        findViewById(R.id.btn_pick_pdf).setOnClickListener(v -> pick(REQ_PDF));
        findViewById(R.id.btn_pick_image).setOnClickListener(v -> pick(REQ_IMAGE));
        findViewById(R.id.btn_last_scan).setOnClickListener(v -> openLastScan());

        for (int id : new int[]{R.id.btn_word, R.id.btn_txt, R.id.btn_md, R.id.btn_html,
                R.id.btn_pptx, R.id.btn_images, R.id.btn_ocr, R.id.btn_split}) {
            Button button = findViewById(id);
            actionButtons.add(button);
            button.setOnClickListener(v -> handle(id));
        }

        refreshSource();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        worker.shutdownNow();
    }

    /* --------------------------------------------------------------- source */

    private void pick(int requestCode) {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType(requestCode == REQ_PDF ? "application/pdf" : "image/*");
        try {
            startActivityForResult(intent, requestCode);
        } catch (Exception error) {
            toast("Aucun sélecteur de fichiers disponible");
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (resultCode != RESULT_OK || data == null || data.getData() == null) {
            return;
        }
        Uri uri = data.getData();
        String name = displayName(uri);
        boolean isPdf = requestCode == REQ_PDF || name.toLowerCase().endsWith(".pdf");
        try {
            File cached = copyToCache(uri, name);
            source = cached;
            sourceName = name;
            sourceIsPdf = isPdf;
            refreshSource();
        } catch (Exception error) {
            toast("Lecture impossible : " + error.getMessage());
        }
    }

    private String displayName(Uri uri) {
        try (android.database.Cursor cursor =
                     getContentResolver().query(uri, null, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) {
                int index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (index >= 0) {
                    String value = cursor.getString(index);
                    if (value != null && !value.isEmpty()) {
                        return value;
                    }
                }
            }
        } catch (Exception ignored) {
            // nom générique en secours
        }
        return "document";
    }

    private File copyToCache(Uri uri, String name) throws Exception {
        File dir = new File(getCacheDir(), "convert");
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IllegalStateException("stockage indisponible");
        }
        String safe = Saver.baseName(name);
        String extension = name.toLowerCase().endsWith(".pdf") ? ".pdf" : ".jpg";
        File out = new File(dir, safe + "-" + System.currentTimeMillis() + extension);
        try (InputStream in = getContentResolver().openInputStream(uri);
             OutputStream stream = new FileOutputStream(out)) {
            if (in == null) {
                throw new IllegalStateException("fichier illisible");
            }
            Saver.copy(in, stream);
        }
        return out;
    }

    private void openLastScan() {
        File latest = null;
        File[] candidates = new File[]{
                new File(getExternalFilesDir(android.os.Environment.DIRECTORY_DOWNLOADS), ""),
                new File(android.os.Environment.getExternalStoragePublicDirectory(
                        android.os.Environment.DIRECTORY_DOWNLOADS), "ScanFlow")
        };
        for (File dir : candidates) {
            File[] files = dir.listFiles();
            if (files == null) {
                continue;
            }
            for (File file : files) {
                if (file.getName().toLowerCase().endsWith(".pdf")) {
                    if (latest == null || file.lastModified() > latest.lastModified()) {
                        latest = file;
                    }
                }
            }
        }
        if (latest == null) {
            toast("Aucun PDF trouvé : créez d'abord un scan");
            return;
        }
        source = latest;
        sourceName = latest.getName();
        sourceIsPdf = true;
        refreshSource();
    }

    private void refreshSource() {
        if (source == null) {
            sourceLabel.setText(R.string.convert_no_source);
        } else {
            sourceLabel.setText(sourceName + "  •  " + Math.max(1, source.length() / 1024) + " Ko");
        }
        boolean ready = source != null;
        boolean pdf = ready && sourceIsPdf;
        for (Button button : actionButtons) {
            int id = button.getId();
            boolean needsPdf = id == R.id.btn_word || id == R.id.btn_txt || id == R.id.btn_md
                    || id == R.id.btn_html || id == R.id.btn_pptx || id == R.id.btn_split;
            button.setEnabled(needsPdf ? pdf : ready);
            button.setAlpha(button.isEnabled() ? 1f : 0.45f);
        }
    }

    /* ------------------------------------------------------------ actions */

    private void handle(int id) {
        if (source == null) {
            toast("Choisissez d'abord un document");
            return;
        }
        if (id == R.id.btn_word) {
            convertText("docx");
        } else if (id == R.id.btn_txt) {
            convertText("txt");
        } else if (id == R.id.btn_md) {
            convertText("md");
        } else if (id == R.id.btn_html) {
            convertText("html");
        } else if (id == R.id.btn_pptx) {
            convertText("pptx");
        } else if (id == R.id.btn_images) {
            convertImages();
        } else if (id == R.id.btn_ocr) {
            convertOcr();
        } else if (id == R.id.btn_split) {
            convertSplit();
        }
    }

    private void setBusy(boolean busy, String message) {
        progress.setVisibility(busy ? View.VISIBLE : View.GONE);
        for (Button button : actionButtons) {
            button.setEnabled(!busy);
        }
        if (busy) {
            status.setText(message);
        }
    }

    /** Texte du document : couche texte du PDF, sinon OCR automatique. */
    private void textOfSource(final File file, final boolean pdf, final TextCallback callback) {
        if (!pdf) {
            Bitmap bitmap = BitmapFactory.decodeFile(file.getAbsolutePath());
            if (bitmap == null) {
                callback.onText(null, new IllegalStateException("image illisible"));
                return;
            }
            Ocr.recognize(bitmap, (text, error) -> {
                bitmap.recycle();
                callback.onText(text, error);
            });
            return;
        }
        worker.execute(() -> {
            String text = null;
            Exception failure = null;
            int pages = 0;
            try {
                text = PdfTools.extractText(file);
                pages = PdfTools.pageCount(file);
            } catch (Exception error) {
                failure = error;
            }
            if (failure != null) {
                callback.onText(null, failure);
                return;
            }
            if (text != null && !text.trim().isEmpty()) {
                callback.onText(text, null);
                return;
            }
            // PDF scanné : aucune couche texte → OCR des pages rendues
            final int pageTotal = pages;
            runOnUiThread(() -> status.setText(getString(R.string.convert_ocr_running, pageTotal)));
            Ocr.recognizePdf(file, pages, callback::onText);
        });
    }

    private interface TextCallback {
        void onText(String text, Exception error);
    }

    private void convertText(final String kind) {
        setBusy(true, getString(R.string.convert_working));
        textOfSource(source, sourceIsPdf, (text, error) -> {
            if (error != null || text == null) {
                finishWithError(error == null
                        ? getString(R.string.convert_no_text)
                        : error.getMessage());
                return;
            }
            if (text.trim().isEmpty()) {
                finishWithError(getString(R.string.convert_no_text));
                return;
            }
            worker.execute(() -> {
                try {
                    File output = writeTextOutput(kind, text);
                    Saver.publish(this, output, mimeOf(kind));
                    runOnUiThread(() -> showResult(output, mimeOf(kind)));
                } catch (Exception failure) {
                    finishWithError(failure.getMessage());
                }
            });
        });
    }

    private String mimeOf(String kind) {
        switch (kind) {
            case "docx":
                return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            case "pptx":
                return "application/vnd.openxmlformats-officedocument.presentationml.presentation";
            case "html":
                return "text/html";
            case "md":
                return "text/markdown";
            default:
                return "text/plain";
        }
    }

    private File writeTextOutput(String kind, String text) throws Exception {
        String base = Saver.baseName(sourceName);
        switch (kind) {
            case "docx": {
                File out = Saver.targetFile(this, base + ".docx");
                DocxWriter.write(text, out);
                return out;
            }
            case "pptx": {
                List<String> slides = new ArrayList<>();
                if (sourceIsPdf) {
                    try {
                        slides = PdfTools.extractTextPerPage(source);
                    } catch (Exception ignored) {
                        slides = new ArrayList<>();
                    }
                }
                if (slides.isEmpty()) {
                    slides = new ArrayList<>(Arrays.asList(text.split("\n\n+")));
                }
                File out = Saver.targetFile(this, base + ".pptx");
                DocxWriter.writePptx(slides, out);
                return out;
            }
            case "html": {
                File out = Saver.targetFile(this, base + ".html");
                String escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
                StringBuilder content = new StringBuilder();
                for (String line : escaped.replace("\r\n", "\n").split("\n", -1)) {
                    content.append(line.trim().isEmpty() ? "<p>&nbsp;</p>"
                            : "<p>" + line + "</p>").append("\n");
                }
                String html = "<!doctype html>\n<html lang=\"fr\">\n<head>\n"
                        + "<meta charset=\"utf-8\">\n<title>" + base + "</title>\n"
                        + "<style>body{font-family:sans-serif;max-width:760px;margin:40px auto;"
                        + "line-height:1.55;padding:0 18px;color:#111}p{margin:0 0 10px}</style>\n"
                        + "</head>\n<body>\n" + content + "</body>\n</html>\n";
                try (OutputStream out2 = new FileOutputStream(out)) {
                    out2.write(html.getBytes(StandardCharsets.UTF_8));
                }
                return out;
            }
            case "md": {
                File out = Saver.targetFile(this, base + ".md");
                String md = "# " + base + "\n\n" + text.trim() + "\n";
                try (OutputStream out2 = new FileOutputStream(out)) {
                    out2.write(md.getBytes(StandardCharsets.UTF_8));
                }
                return out;
            }
            default: {
                File out = Saver.targetFile(this, base + ".txt");
                try (OutputStream out2 = new FileOutputStream(out)) {
                    out2.write(text.getBytes(StandardCharsets.UTF_8));
                }
                return out;
            }
        }
    }

    private void convertOcr() {
        setBusy(true, getString(R.string.convert_ocr_working));
        textOfSource(source, sourceIsPdf, (text, error) -> {
            if (error != null || text == null || text.trim().isEmpty()) {
                finishWithError(error == null ? getString(R.string.convert_no_text)
                        : getString(R.string.convert_ocr_failed) + " " + error.getMessage());
                return;
            }
            worker.execute(() -> {
                try {
                    String base = Saver.baseName(sourceName);
                    File out = Saver.targetFile(this, base + "-texte.txt");
                    try (OutputStream stream = new FileOutputStream(out)) {
                        stream.write(text.getBytes(StandardCharsets.UTF_8));
                    }
                    Saver.publish(this, out, "text/plain");
                    runOnUiThread(() -> showResult(out, "text/plain"));
                } catch (Exception failure) {
                    finishWithError(failure.getMessage());
                }
            });
        });
    }

    private void convertImages() {
        setBusy(true, getString(R.string.convert_working));
        if (!sourceIsPdf) {
            // image → PDF (une page)
            worker.execute(() -> {
                try {
                    Bitmap bitmap = BitmapFactory.decodeFile(source.getAbsolutePath());
                    if (bitmap == null) {
                        throw new IllegalStateException("image illisible");
                    }
                    File out = Saver.targetFile(this,
                            Saver.baseName(sourceName) + "-" + Saver.stamp() + ".pdf");
                    PdfTools.imagesToPdf(java.util.Collections.singletonList(bitmap), out);
                    bitmap.recycle();
                    Saver.publish(this, out, "application/pdf");
                    runOnUiThread(() -> showResult(out, "application/pdf"));
                } catch (Exception failure) {
                    finishWithError(failure.getMessage());
                }
            });
            return;
        }
        worker.execute(() -> {
            try {
                File dir = new File(getExternalFilesDir(null),
                        "ScanFlow/images-" + Saver.baseName(sourceName) + "-" + Saver.stamp());
                List<File> pages = PdfTools.renderPages(source, dir,
                        Saver.baseName(sourceName));
                for (File page : pages) {
                    Saver.publish(this, page, "image/png");
                }
                final List<File> created = pages;
                runOnUiThread(() -> {
                    setBusy(false, "");
                    showResult(created, "image/png");
                });
            } catch (Exception failure) {
                finishWithError(failure.getMessage());
            }
        });
    }

    private void convertSplit() {
        setBusy(true, getString(R.string.convert_working));
        worker.execute(() -> {
            try {
                File dir = new File(getExternalFilesDir(null),
                        "ScanFlow/split-" + Saver.baseName(sourceName) + "-" + Saver.stamp());
                List<File> parts = PdfTools.split(source, dir, Saver.baseName(sourceName));
                for (File part : parts) {
                    Saver.publish(this, part, "application/pdf");
                }
                runOnUiThread(() -> {
                    setBusy(false, "");
                    showResult(parts, "application/pdf");
                });
            } catch (Exception failure) {
                finishWithError(failure.getMessage());
            }
        });
    }

    /* ------------------------------------------------------------- sortie */

    private void finishWithError(String message) {
        runOnUiThread(() -> {
            setBusy(false, "");
            status.setText(message == null ? getString(R.string.convert_failed) : message);
            toast(message == null ? getString(R.string.convert_failed) : message);
            refreshSource();
        });
    }

    private void showResult(List<File> files, String mimeType) {
        if (files == null || files.isEmpty()) {
            finishWithError(getString(R.string.convert_failed));
            return;
        }
        setBusy(false, "");
        String message = files.size() == 1
                ? files.get(0).getName()
                : files.size() + " fichiers créés";
        status.setText(message + "\n" + getString(R.string.convert_saved));
        List<Uri> uris = new ArrayList<>();
        for (File file : files) {
            uris.add(FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", file));
        }
        new AlertDialog.Builder(this)
                .setTitle(files.size() == 1 ? R.string.convert_done : R.string.convert_done_multi)
                .setMessage(message + "\n\n" + getString(R.string.convert_saved))
                .setPositiveButton(R.string.open_pdf, (dialog, which) -> open(uris.get(0), mimeType))
                .setNeutralButton(R.string.share_pdf, (dialog, which) -> share(uris, mimeType))
                .setNegativeButton("Fermer", null)
                .show();
        refreshSource();
    }

    private void showResult(File file, String mimeType) {
        showResult(java.util.Collections.singletonList(file), mimeType);
    }

    private void open(Uri uri, String mimeType) {
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(uri, mimeType);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            startActivity(intent);
        } catch (Exception error) {
            toast("Aucune application pour ouvrir ce fichier : il est dans Téléchargements/ScanFlow");
        }
    }

    private void share(List<Uri> uris, String mimeType) {
        Intent intent;
        if (uris.size() == 1) {
            intent = new Intent(Intent.ACTION_SEND);
            intent.putExtra(Intent.EXTRA_STREAM, uris.get(0));
        } else {
            intent = new Intent(Intent.ACTION_SEND_MULTIPLE);
            intent.putParcelableArrayListExtra(Intent.EXTRA_STREAM, new ArrayList<>(uris));
        }
        intent.setType(mimeType);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivity(Intent.createChooser(intent, getString(R.string.share_pdf)));
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
    }
}
