package app.scanflow.mobile;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ProgressBar;
import android.widget.Toast;

/**
 * Application complète : la même interface que le site ScanFlow, servie par le serveur
 * configuré (scan, conversions, OCR, outils PDF). Le design Material 3 est appliqué
 * automatiquement côté web (détection Android).
 */
public class WebAppActivity extends Activity {

    private static final int REQ_FILE = 2001;

    private WebView webView;
    private ProgressBar progress;
    private View errorPanel;
    private ValueCallback<Uri[]> fileCallback;
    private Uri cameraOutputUri;
    private String serverUrl;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_web);

        serverUrl = Prefs.getServerUrl(this);
        if (serverUrl.isEmpty()) {
            startActivity(new Intent(this, SetupActivity.class));
            finish();
            return;
        }

        webView = findViewById(R.id.webview);
        progress = findViewById(R.id.progress);
        errorPanel = findViewById(R.id.error_panel);

        findViewById(R.id.btn_retry).setOnClickListener(v -> {
            errorPanel.setVisibility(View.GONE);
            webView.reload();
        });
        findViewById(R.id.btn_change_server).setOnClickListener(v ->
                startActivity(new Intent(this, SetupActivity.class)));

        configureWebView();
        webView.loadUrl(serverUrl + "/?tab=scan&android=1");
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        new android.app.AlertDialog.Builder(this)
                .setTitle("ScanFlow")
                .setItems(new CharSequence[]{"Ouvrir le scanner hors-ligne", "Quitter"},
                        (dialog, which) -> {
                            if (which == 0) {
                                startActivity(new Intent(this, MainActivity.class));
                            }
                            finish();
                        })
                .setNegativeButton("Annuler", null)
                .show();
    }

    @Override
    protected void onResume() {
        super.onResume();
        String current = Prefs.getServerUrl(this);
        if (current.isEmpty()) {
            finish();
        } else if (!current.equals(serverUrl) && webView != null) {
            serverUrl = current;
            webView.loadUrl(serverUrl + "/?tab=scan&android=1");
        }
    }

    private void configureWebView() {
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setBuiltInZoomControls(false);
        settings.setUserAgentString(settings.getUserAgentString() + " ScanFlowAndroid/1.0");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (uri.getHost() != null && serverUrl.contains(uri.getHost())) {
                    return false;   // navigation interne
                }
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (Exception ignored) {
                }
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        WebResourceError error) {
                if (request.isForMainFrame()) {
                    errorPanel.setVisibility(View.VISIBLE);
                    progress.setVisibility(View.GONE);
                }
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                progress.setVisibility(View.GONE);
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                progress.setVisibility(newProgress >= 100 ? View.GONE : View.VISIBLE);
                progress.setProgress(newProgress);
            }

            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (fileCallback != null) {
                    fileCallback.onReceiveValue(null);
                }
                fileCallback = callback;
                Intent content = new Intent(Intent.ACTION_GET_CONTENT);
                content.addCategory(Intent.CATEGORY_OPENABLE);
                content.setType("*/*");
                content.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);

                Intent capture = null;
                if (params.isCaptureEnabled()) {
                    capture = new Intent(android.provider.MediaStore.ACTION_IMAGE_CAPTURE);
                    cameraOutputUri = captureUri();
                    if (cameraOutputUri != null) {
                        capture.putExtra(android.provider.MediaStore.EXTRA_OUTPUT, cameraOutputUri);
                        capture.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                    }
                }

                Intent chooser = Intent.createChooser(content, "Choisir une source");
                if (capture != null) {
                    chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{capture});
                }
                try {
                    startActivityForResult(chooser, REQ_FILE);
                } catch (Exception error) {
                    fileCallback = null;
                    return false;
                }
                return true;
            }
        });

        webView.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String contentDisposition,
                                        String mimeType, long contentLength) {
                try {
                    DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
                    String fileName = URLUtil.guessFileName(url, contentDisposition, mimeType);
                    request.setMimeType(mimeType);
                    request.addRequestHeader("User-Agent", userAgent);
                    String cookies = CookieManager.getInstance().getCookie(url);
                    if (cookies != null) {
                        request.addRequestHeader("Cookie", cookies);
                    }
                    request.setTitle(fileName);
                    request.setNotificationVisibility(
                            DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                    request.setDestinationInExternalPublicDir(
                            Environment.DIRECTORY_DOWNLOADS, "ScanFlow/" + fileName);
                    DownloadManager manager =
                            (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
                    manager.enqueue(request);
                    Toast.makeText(WebAppActivity.this,
                            "Téléchargement : " + fileName, Toast.LENGTH_SHORT).show();
                } catch (Exception error) {
                    Toast.makeText(WebAppActivity.this,
                            "Téléchargement impossible", Toast.LENGTH_SHORT).show();
                }
            }
        });
    }

    private Uri captureUri() {
        try {
            java.io.File dir = new java.io.File(getCacheDir(), "captures");
            if (!dir.exists() && !dir.mkdirs()) {
                return null;
            }
            java.io.File file = new java.io.File(dir, "web-" + System.currentTimeMillis() + ".jpg");
            return androidx.core.content.FileProvider.getUriForFile(
                    this, getPackageName() + ".fileprovider", file);
        } catch (Exception error) {
            return null;
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_FILE || fileCallback == null) {
            return;
        }
        Uri[] results = null;
        if (resultCode == RESULT_OK) {
            if (data == null || data.getData() == null) {
                if (cameraOutputUri != null) {
                    results = new Uri[]{cameraOutputUri};
                }
            } else if (data.getClipData() != null) {
                int count = data.getClipData().getItemCount();
                results = new Uri[count];
                for (int i = 0; i < count; i++) {
                    results[i] = data.getClipData().getItemAt(i).getUri();
                }
            } else {
                results = new Uri[]{data.getData()};
            }
        }
        fileCallback.onReceiveValue(results);
        fileCallback = null;
        cameraOutputUri = null;
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
        }
        super.onDestroy();
    }
}
