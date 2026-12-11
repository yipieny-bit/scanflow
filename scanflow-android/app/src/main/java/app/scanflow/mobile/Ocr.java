package app.scanflow.mobile;

import android.graphics.Bitmap;

import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.latin.TextRecognizerOptions;

/**
 * OCR 100 % hors-ligne (ML Kit embarqué dans l'application) :
 * transforme une photo ou une page de PDF en texte modifiable.
 */
public final class Ocr {

    public interface Callback {
        void onDone(String text, Exception error);
    }

    private Ocr() {
    }

    public static void recognize(Bitmap bitmap, Callback callback) {
        TextRecognizer recognizer =
                TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS);
        InputImage image = InputImage.fromBitmap(bitmap, 0);
        recognizer.process(image)
                .addOnSuccessListener(result -> {
                    callback.onDone(result.getText(), null);
                    recognizer.close();
                })
                .addOnFailureListener(error -> {
                    callback.onDone(null, error);
                    recognizer.close();
                });
    }

    /**
     * OCR page par page d'un PDF (pour les documents scannés, sans couche texte).
     * Le rappel est invoqué une seule fois, à la fin, en arrière-plan.
     */
    public static void recognizePdf(final java.io.File pdf, final int pageCount,
                                    final Callback callback) {
        final StringBuilder collected = new StringBuilder();
        recognizePage(pdf, 0, pageCount, collected, callback);
    }

    private static void recognizePage(final java.io.File pdf, final int index, final int pageCount,
                                      final StringBuilder collected, final Callback callback) {
        if (index >= pageCount) {
            callback.onDone(collected.toString().trim(), null);
            return;
        }
        Bitmap bitmap;
        try {
            bitmap = PdfTools.renderPageBitmap(pdf, index);
        } catch (Exception error) {
            callback.onDone(null, error);
            return;
        }
        recognize(bitmap, (text, error) -> {
            bitmap.recycle();
            if (error != null) {
                callback.onDone(collected.toString().trim(), error);
                return;
            }
            if (text != null && !text.trim().isEmpty()) {
                if (collected.length() > 0) {
                    collected.append("\n\n");
                }
                collected.append(text.trim());
            }
            recognizePage(pdf, index + 1, pageCount, collected, callback);
        });
    }
}
