package app.scanflow.mobile;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Réglage de l'adresse du serveur ScanFlow (débloque conversions, OCR et outils PDF). */
public class SetupActivity extends Activity {

    private EditText field;
    private TextView status;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_setup);

        field = findViewById(R.id.server_url);
        status = findViewById(R.id.status);
        Button test = findViewById(R.id.btn_test);
        Button save = findViewById(R.id.btn_save);
        Button clear = findViewById(R.id.btn_clear);

        String current = Prefs.getServerUrl(this);
        if (!current.isEmpty()) {
            field.setText(current);
            field.setSelection(current.length());
        }

        test.setOnClickListener(v -> testConnection());
        save.setOnClickListener(v -> saveAndContinue());
        clear.setOnClickListener(v -> {
            Prefs.clearServer(this);
            status.setText("Mode hors-ligne : photos → PDF uniquement.");
            Intent intent = new Intent(this, MainActivity.class);
            intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
            finish();
        });
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        worker.shutdownNow();
    }

    private void testConnection() {
        final String url = Prefs.normalize(field.getText().toString());
        if (!Prefs.isValid(url)) {
            status.setText(R.string.setup_invalid);
            return;
        }
        status.setText(R.string.setup_testing);
        worker.execute(() -> {
            boolean ok = ping(url + "/api/health");
            runOnUiThread(() -> status.setText(
                    ok ? getString(R.string.setup_ok) : getString(R.string.setup_fail)));
        });
    }

    private void saveAndContinue() {
        String raw = field.getText().toString();
        if (raw.trim().isEmpty()) {
            status.setText(R.string.setup_invalid);
            return;
        }
        String url = Prefs.normalize(raw);
        if (!Prefs.isValid(url)) {
            status.setText(R.string.setup_invalid);
            return;
        }
        Prefs.setServerUrl(this, url);
        Intent intent = new Intent(this, WebAppActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP);
        startActivity(intent);
        finish();
    }

    private boolean ping(String healthUrl) {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(healthUrl).openConnection();
            connection.setConnectTimeout(6000);
            connection.setReadTimeout(6000);
            connection.setRequestMethod("GET");
            int code = connection.getResponseCode();
            if (code != 200) {
                return false;
            }
            try (InputStream in = connection.getInputStream()) {
                byte[] buffer = new byte[512];
                int read = in.read(buffer);
                return read > 0;
            }
        } catch (Exception error) {
            return false;
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }
}
