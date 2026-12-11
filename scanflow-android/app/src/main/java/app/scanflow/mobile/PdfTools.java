package app.scanflow.mobile;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.pdf.PdfDocument;
import android.graphics.pdf.PdfRenderer;
import android.os.ParcelFileDescriptor;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;

import com.tom_roush.pdfbox.android.PDFBoxResourceLoader;
import com.tom_roush.pdfbox.pdmodel.PDDocument;
import com.tom_roush.pdfbox.pdmodel.PDPage;
import com.tom_roush.pdfbox.text.PDFTextStripper;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * Conversions 100 % locales (aucun serveur, aucune connexion) :
 * lecture de PDF, extraction de texte, rendu des pages en images,
 * assemblage de PDF, texte → PDF, fusion / découpage.
 */
public final class PdfTools {

    private static final int A4_WIDTH = 595;   // points
    private static final int A4_HEIGHT = 842;

    private PdfTools() {
    }

    /** À appeler une fois au démarrage de l'application. */
    public static void init(Context context) {
        try {
            PDFBoxResourceLoader.init(context.getApplicationContext());
        } catch (Throwable ignored) {
            // si l'initialisation échoue, les autres fonctions (rendu natif) restent utilisables
        }
    }

    /* ------------------------------------------------------- extraction texte */

    /** Texte complet du PDF. Chaîne vide si le PDF est une image sans couche texte. */
    public static String extractText(File pdf) throws Exception {
        try (InputStream in = new FileInputStream(pdf);
             PDDocument document = PDDocument.load(in)) {
            PDFTextStripper stripper = new PDFTextStripper();
            stripper.setSortByPosition(true);
            return stripper.getText(document);
        }
    }

    public static int pageCount(File pdf) throws Exception {
        try (InputStream in = new FileInputStream(pdf);
             PDDocument document = PDDocument.load(in)) {
            return document.getNumberOfPages();
        }
    }

    /** Une entrée de texte par page (sert au PPTX : une diapositive par page). */
    public static List<String> extractTextPerPage(File pdf) throws Exception {
        List<String> pages = new ArrayList<>();
        try (InputStream in = new FileInputStream(pdf);
             PDDocument document = PDDocument.load(in)) {
            PDFTextStripper stripper = new PDFTextStripper();
            stripper.setSortByPosition(true);
            int total = document.getNumberOfPages();
            for (int i = 1; i <= total; i++) {
                stripper.setStartPage(i);
                stripper.setEndPage(i);
                pages.add(stripper.getText(document));
            }
        }
        return pages;
    }

    /* --------------------------------------------------------- PDF → images */

    /** Rend chaque page du PDF en PNG. Retourne la liste des fichiers créés. */
    public static List<File> renderPages(File pdf, File outputDir, String prefix) throws Exception {
        List<File> files = new ArrayList<>();
        if (!outputDir.exists() && !outputDir.mkdirs()) {
            throw new IllegalStateException("dossier de sortie indisponible");
        }
        try (ParcelFileDescriptor descriptor =
                     ParcelFileDescriptor.open(pdf, ParcelFileDescriptor.MODE_READ_ONLY);
             PdfRenderer renderer = new PdfRenderer(descriptor)) {
            int count = renderer.getPageCount();
            for (int index = 0; index < count; index++) {
                try (PdfRenderer.Page page = renderer.openPage(index)) {
                    int width = Math.max(page.getWidth() * 2, 600);
                    int height = Math.max(page.getHeight() * 2, 800);
                    try {
                        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
                        Canvas canvas = new Canvas(bitmap);
                        canvas.drawColor(Color.WHITE);
                        page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                        File out = new File(outputDir, prefix + "-page" + (index + 1) + ".png");
                        try (OutputStream stream = new FileOutputStream(out)) {
                            bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream);
                        }
                        files.add(out);
                        bitmap.recycle();
                    } catch (OutOfMemoryError memory) {
                        throw new IllegalStateException("page " + (index + 1)
                                + " trop grande pour la mémoire de l'appareil");
                    }
                }
            }
        }
        return files;
    }

    /** Rend une page précise en bitmap (sert à l'OCR d'un PDF scanné). */
    public static Bitmap renderPageBitmap(File pdf, int index) throws Exception {
        try (ParcelFileDescriptor descriptor =
                     ParcelFileDescriptor.open(pdf, ParcelFileDescriptor.MODE_READ_ONLY);
             PdfRenderer renderer = new PdfRenderer(descriptor)) {
            try (PdfRenderer.Page page = renderer.openPage(index)) {
                int width = Math.max(page.getWidth() * 2, 800);
                int height = Math.max(page.getHeight() * 2, 1100);
                Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
                Canvas canvas = new Canvas(bitmap);
                canvas.drawColor(Color.WHITE);
                page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                return bitmap;
            }
        }
    }

    /* --------------------------------------------------------- texte → PDF */

    /** Écrit un PDF A4 paginé à partir d'un texte brut. */
    public static void textToPdf(Context context, String text, String title, File output) throws Exception {
        PdfDocument document = new PdfDocument();
        TextPaint paint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(Color.BLACK);
        paint.setTextSize(11f);

        int margin = 46;
        int usableWidth = A4_WIDTH - margin * 2;
        int usableHeight = A4_HEIGHT - margin * 2;
        String content = (title == null || title.isEmpty()) ? text : title + "\n\n" + text;
        int pageNumber = 1;
        int start = 0;

        while (start < content.length()) {
            PdfDocument.PageInfo info =
                    new PdfDocument.PageInfo.Builder(A4_WIDTH, A4_HEIGHT, pageNumber).create();
            PdfDocument.Page page = document.startPage(info);
            Canvas canvas = page.getCanvas();
            canvas.drawColor(Color.WHITE);

            StaticLayout layout = StaticLayout.Builder
                    .obtain(content.substring(start), 0, content.length() - start, paint, usableWidth)
                    .setAlignment(Layout.Alignment.ALIGN_NORMAL)
                    .setLineSpacing(2f, 1.08f)
                    .setIncludePad(false)
                    .build();
            canvas.save();
            canvas.translate(margin, margin);
            layout.draw(canvas);
            canvas.restore();

            int visibleLines = layout.getLineForVertical(usableHeight);
            if (visibleLines <= 0 || layout.getLineCount() <= visibleLines) {
                document.finishPage(page);
                break;
            }
            start += layout.getLineEnd(visibleLines - 1);
            document.finishPage(page);
            pageNumber++;
            if (start >= content.length()) {
                break;
            }
        }

        try (OutputStream out = new FileOutputStream(output)) {
            document.writeTo(out);
        } finally {
            document.close();
        }
    }

    /** Assemble plusieurs images en un PDF A4 multipage. */
    public static void imagesToPdf(List<Bitmap> images, File output) throws Exception {
        PdfDocument document = new PdfDocument();
        Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.ANTI_ALIAS_FLAG);
        int index = 0;
        for (Bitmap bitmap : images) {
            PdfDocument.PageInfo info =
                    new PdfDocument.PageInfo.Builder(A4_WIDTH, A4_HEIGHT, ++index).create();
            PdfDocument.Page page = document.startPage(info);
            Canvas canvas = page.getCanvas();
            canvas.drawColor(Color.WHITE);
            float scale = Math.min((float) A4_WIDTH / bitmap.getWidth(),
                    (float) A4_HEIGHT / bitmap.getHeight());
            float drawWidth = bitmap.getWidth() * scale;
            float drawHeight = bitmap.getHeight() * scale;
            Rect src = new Rect(0, 0, bitmap.getWidth(), bitmap.getHeight());
            RectF dst = new RectF((A4_WIDTH - drawWidth) / 2f, (A4_HEIGHT - drawHeight) / 2f,
                    (A4_WIDTH + drawWidth) / 2f, (A4_HEIGHT + drawHeight) / 2f);
            canvas.drawBitmap(bitmap, src, dst, paint);
            document.finishPage(page);
        }
        if (index == 0) {
            document.close();
            throw new IllegalStateException("aucune image lisible");
        }
        try (OutputStream out = new FileOutputStream(output)) {
            document.writeTo(out);
        } finally {
            document.close();
        }
    }

    /* ------------------------------------------------------- fusion / coupe */

    public static void merge(List<File> sources, File output) throws Exception {
        try (PDDocument result = new PDDocument()) {
            for (File source : sources) {
                try (InputStream in = new FileInputStream(source);
                     PDDocument current = PDDocument.load(in)) {
                    for (PDPage page : current.getPages()) {
                        result.importPage(page);
                    }
                }
            }
            result.save(output);
        }
    }

    /** Découpe le PDF : un fichier par page, dans le dossier indiqué. */
    public static List<File> split(File pdf, File outputDir, String prefix) throws Exception {
        List<File> files = new ArrayList<>();
        if (!outputDir.exists() && !outputDir.mkdirs()) {
            throw new IllegalStateException("dossier de sortie indisponible");
        }
        try (InputStream in = new FileInputStream(pdf);
             PDDocument document = PDDocument.load(in)) {
            int total = document.getNumberOfPages();
            for (int i = 0; i < total; i++) {
                try (PDDocument page = new PDDocument()) {
                    page.addPage(document.getPage(i));
                    File out = new File(outputDir, prefix + "-page" + (i + 1) + ".pdf");
                    page.save(out);
                    files.add(out);
                }
            }
        }
        return files;
    }
}
