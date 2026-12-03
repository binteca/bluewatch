package io.binteca.bluewatch;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ProgressBar;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Dashboard client for a BlueWatch server. The server does the scanning; this
 * app remembers its address and shows its web dashboard.
 */
public class MainActivity extends Activity {
    private static final String PREFS = "bluewatch";
    private static final String KEY_SERVER = "serverURL";

    private final ExecutorService background = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());

    private SharedPreferences prefs;
    private Uri server;

    private View setup;
    private View dashboard;
    private View failure;
    private EditText address;
    private TextView problem;
    private Button connect;
    private WebView web;
    private ProgressBar progress;
    private TextView failureTitle;
    private TextView failureMessage;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

        setup = findViewById(R.id.setup);
        dashboard = findViewById(R.id.dashboard);
        failure = findViewById(R.id.failure);
        address = findViewById(R.id.address);
        problem = findViewById(R.id.problem);
        connect = findViewById(R.id.connect);
        web = findViewById(R.id.web);
        progress = findViewById(R.id.progress);
        failureTitle = findViewById(R.id.failure_title);
        failureMessage = findViewById(R.id.failure_message);

        configureWebView();

        connect.setOnClickListener(v -> connect());
        address.setOnEditorActionListener((v, action, event) -> {
            if (action == EditorInfo.IME_ACTION_GO || action == EditorInfo.IME_ACTION_DONE) {
                connect();
                return true;
            }
            return false;
        });
        findViewById(R.id.home).setOnClickListener(v -> loadHome());
        findViewById(R.id.reload).setOnClickListener(v -> reload());
        findViewById(R.id.retry).setOnClickListener(v -> reload());
        findViewById(R.id.server).setOnClickListener(v -> confirmChangeServer());
        findViewById(R.id.failure_change).setOnClickListener(v -> confirmChangeServer());

        String saved = prefs.getString(KEY_SERVER, null);
        if (saved != null) {
            server = Uri.parse(saved);
            showDashboard();
            if (savedInstanceState == null || web.restoreState(savedInstanceState) == null) {
                loadHome();
            }
        } else {
            showSetup();
        }
    }

    private void configureWebView() {
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);  // the dashboard is a JavaScript application
        settings.setDomStorageEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        CookieManager.getInstance().setAcceptCookie(true);  // keeps the dashboard session

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int value) {
                progress.setProgress(value);
                progress.setVisibility(value < 100 ? View.VISIBLE : View.INVISIBLE);
            }
        });

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri target = request.getUrl();
                if (isSameServer(target)) {
                    return false;
                }
                // Vendor look-ups, map links and the like open in the browser.
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, target));
                } catch (Exception ignored) {
                    // No app can open it; stay on the dashboard.
                }
                return true;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                failure.setVisibility(View.GONE);
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    showFailure(String.valueOf(error.getDescription()));
                }
            }
        });
    }

    private boolean isSameServer(Uri target) {
        return server != null
                && target.getHost() != null
                && target.getHost().equalsIgnoreCase(server.getHost())
                && target.getPort() == server.getPort();
    }

    /**
     * Turns what a person typed ("192.168.1.20", "pi.local:8080",
     * "https://watch.example") into a base address. The default is plain HTTP
     * on BlueWatch's default port, which is what a fresh install serves.
     */
    static Uri normalise(String input) {
        String text = input == null ? "" : input.trim();
        if (text.isEmpty()) {
            return null;
        }
        if (!text.contains("://")) {
            text = "http://" + text;
        }
        Uri parsed = Uri.parse(text);
        String scheme = parsed.getScheme() == null ? "" : parsed.getScheme().toLowerCase();
        String host = parsed.getHost();
        if (!(scheme.equals("http") || scheme.equals("https")) || host == null || host.isEmpty()) {
            return null;
        }
        int port = parsed.getPort();
        if (port == -1 && scheme.equals("http")) {
            port = 8080;
        }
        String authority = host.contains(":") ? "[" + host + "]" : host;
        if (port != -1) {
            authority += ":" + port;
        }
        return new Uri.Builder().scheme(scheme).encodedAuthority(authority).build();
    }

    private void connect() {
        final Uri candidate = normalise(address.getText().toString());
        if (candidate == null) {
            showProblem(getString(R.string.bad_address));
            return;
        }
        problem.setVisibility(View.GONE);
        setChecking(true);
        background.execute(() -> {
            final String error = probe(candidate);
            main.post(() -> {
                setChecking(false);
                if (error != null) {
                    showProblem(error);
                    return;
                }
                server = candidate;
                prefs.edit().putString(KEY_SERVER, candidate.toString()).apply();
                hideKeyboard();
                showDashboard();
                loadHome();
            });
        });
    }

    /**
     * /api/auth/status is public on every BlueWatch server, with or without a
     * dashboard password, and always reports auth_enabled. Returns null when
     * the address is a BlueWatch server, otherwise what to tell the person.
     */
    private String probe(Uri base) {
        HttpURLConnection connection = null;
        try {
            URL url = new URL(base.toString() + "/api/auth/status");
            connection = (HttpURLConnection) url.openConnection();
            connection.setConnectTimeout(8000);
            connection.setReadTimeout(8000);
            if (connection.getResponseCode() != 200) {
                return getString(R.string.not_bluewatch);
            }
            try (InputStream in = connection.getInputStream()) {
                ByteArrayOutputStream body = new ByteArrayOutputStream();
                byte[] buffer = new byte[4096];
                int read;
                while ((read = in.read(buffer)) != -1 && body.size() < 65536) {
                    body.write(buffer, 0, read);
                }
                JSONObject json = new JSONObject(new String(body.toByteArray(), StandardCharsets.UTF_8));
                return json.has("auth_enabled") ? null : getString(R.string.not_bluewatch);
            }
        } catch (org.json.JSONException notJson) {
            return getString(R.string.not_bluewatch);
        } catch (Exception e) {
            String why = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            return getString(R.string.unreachable, why);
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private void setChecking(boolean checking) {
        connect.setEnabled(!checking);
        address.setEnabled(!checking);
        connect.setText(checking ? R.string.checking : R.string.connect);
    }

    private void showProblem(String message) {
        problem.setText(message);
        problem.setVisibility(View.VISIBLE);
    }

    private void showSetup() {
        dashboard.setVisibility(View.GONE);
        setup.setVisibility(View.VISIBLE);
    }

    private void showDashboard() {
        setup.setVisibility(View.GONE);
        failure.setVisibility(View.GONE);
        dashboard.setVisibility(View.VISIBLE);
    }

    private void showFailure(String message) {
        failureTitle.setText(getString(R.string.cannot_reach, serverLabel()));
        failureMessage.setText(message);
        failure.setVisibility(View.VISIBLE);
    }

    private String serverLabel() {
        if (server == null) {
            return "";
        }
        return server.getPort() == -1 ? server.getHost() : server.getHost() + ":" + server.getPort();
    }

    private void loadHome() {
        if (server != null) {
            failure.setVisibility(View.GONE);
            web.loadUrl(server.toString() + "/");
        }
    }

    private void reload() {
        failure.setVisibility(View.GONE);
        if (web.getUrl() == null) {
            loadHome();
        } else {
            web.reload();
        }
    }

    private void confirmChangeServer() {
        new AlertDialog.Builder(this)
                .setTitle(getString(R.string.connected_to, serverLabel()))
                .setPositiveButton(R.string.change_server, (dialog, which) -> {
                    prefs.edit().remove(KEY_SERVER).apply();
                    server = null;
                    web.loadUrl("about:blank");
                    web.clearHistory();
                    address.setText("");
                    showSetup();
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void hideKeyboard() {
        InputMethodManager keyboard = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (keyboard != null) {
            keyboard.hideSoftInputFromWindow(address.getWindowToken(), 0);
        }
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && dashboard.getVisibility() == View.VISIBLE && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (server != null) {
            web.saveState(outState);
        }
    }

    @Override
    protected void onDestroy() {
        background.shutdownNow();
        super.onDestroy();
    }
}
