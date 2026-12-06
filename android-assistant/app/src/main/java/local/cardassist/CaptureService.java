package local.cardassist;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.graphics.drawable.GradientDrawable;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class CaptureService extends Service {
    private static final int OVERLAY = WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY;
    private static final long DRAG_LONG_PRESS_MS = 450;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ExecutorService localWorker = Executors.newSingleThreadExecutor();
    private LocalCardDetector localDetector;
    private TextView localStatus;
    private TextView localDetails;
    private boolean hasLocalOpening;
    private WindowManager window;
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private LinearLayout panel;
    private WindowManager.LayoutParams placement;
    private String game;
    private String origin = "http://127.0.0.1:8013";
    private boolean busy;
    private static final long FRAME_TIMEOUT_MS = 180;
    private static final long RECOVERY_TIMEOUT_MS = 600;
    private PendingCapture pendingCapture;

    private static final class PendingCapture {
        final boolean newGame;
        final long clickedAt;
        long hideRequestedAtNs;
        boolean recovered;
        Runnable timeout;

        PendingCapture(boolean newGame, long clickedAt) {
            this.newGame = newGame;
            this.clickedAt = clickedAt;
        }
    }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        if (intent == null || "stop".equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (projection != null) return START_NOT_STICKY;
        origin = getSharedPreferences("assistant", MODE_PRIVATE)
                .getString("server", origin).replaceAll("/+$", "");
        try {
            NotificationManager notifications = getSystemService(NotificationManager.class);
            notifications.createNotificationChannel(
                    new NotificationChannel("capture", "牌桌分析", NotificationManager.IMPORTANCE_LOW));
            PendingIntent stop = PendingIntent.getService(this, 0,
                    new Intent(this, CaptureService.class).setAction("stop"), PendingIntent.FLAG_IMMUTABLE);
            startForeground(1, new Notification.Builder(this, "capture")
                    .setSmallIcon(android.R.drawable.ic_menu_camera)
                    .setContentTitle("牌桌助手正在读取画面")
                    .addAction(new Notification.Action.Builder(null, "停止", stop).build())
                    .build());
            window = getSystemService(WindowManager.class);
            MediaProjectionManager manager = getSystemService(MediaProjectionManager.class);
            Intent approval = intent.getParcelableExtra("data");
            projection = manager.getMediaProjection(intent.getIntExtra("result", 0), approval);
            projection.registerCallback(new MediaProjection.Callback() {
                @Override public void onStop() { stopSelf(); }
                @Override public void onCapturedContentResize(int w, int h) {
                    if (display != null && w > 0 && h > 0) resize(w, h);
                }
            }, ui);
            Point size = new Point();
            window.getDefaultDisplay().getRealSize(size);
            prepareReader(size.x, size.y);
            display = projection.createVirtualDisplay("牌桌画面", size.x, size.y, density(),
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, reader.getSurface(), null, ui);
            showPanel();
        } catch (RuntimeException error) {
            Log.e("CardCapture", "Unable to start screen capture", error);
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private int density() { return getResources().getDisplayMetrics().densityDpi; }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private void prepareReader(int width, int height) {
        reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 3);
        reader.setOnImageAvailableListener(this::onFrameAvailable, ui);
    }

    private void resize(int width, int height) {
        if (reader == null || (reader.getWidth() == width && reader.getHeight() == height)) return;
        replaceReader(width, height, true);
    }

    private void replaceReader(int width, int height, boolean sizeChanged) {
        ImageReader previous = reader;
        if (display != null) display.setSurface(null);
        if (sizeChanged && display != null) display.resize(width, height, density());
        prepareReader(width, height);
        if (display != null) display.setSurface(reader.getSurface());
        previous.close();
    }

    private void showPanel() {
        panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(6), dp(4), dp(6), dp(4));
        GradientDrawable background = new GradientDrawable();
        background.setColor(Color.argb(180, 248, 248, 248));
        background.setCornerRadius(dp(8));
        background.setStroke(dp(1), Color.DKGRAY);
        panel.setBackground(background);

        LinearLayout actions = new LinearLayout(this);
        button(actions, "开局", () -> scan(true));
        button(actions, "出牌", () -> scan(false));
        button(actions, "关闭", this::stopSelf);
        panel.addView(actions);
        localStatus = new TextView(this);
        localStatus.setTextSize(11);
        localStatus.setText("手机记牌 · 待开局");
        panel.addView(localStatus);
        localDetails = new TextView(this);
        localDetails.setTextSize(11);
        localDetails.setVisibility(View.GONE);
        panel.addView(localDetails);
        localStatus.setOnClickListener(v -> localDetails.setVisibility(
                localDetails.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE));
        installDragTouch(localStatus);

        placement = new WindowManager.LayoutParams(dp(208), -2, OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT);
        placement.gravity = Gravity.TOP | Gravity.LEFT;
        placement.x = getSharedPreferences("assistant", MODE_PRIVATE).getInt("overlay_x", dp(6));
        placement.y = getSharedPreferences("assistant", MODE_PRIVATE).getInt("overlay_y", dp(64));

        panel.setClickable(true);
        installDragTouch(panel);
        window.addView(panel, placement);
    }

    private void installDragTouch(View target) {
        final float[] down = new float[2];
        final int[] origin = new int[2];
        final boolean[] dragging = new boolean[1];
        final Runnable[] longPress = new Runnable[1];
        int touchSlop = ViewConfiguration.get(this).getScaledTouchSlop();
        longPress[0] = () -> dragging[0] = true;

        target.setOnTouchListener((view, event) -> {
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    down[0] = event.getRawX();
                    down[1] = event.getRawY();
                    origin[0] = placement.x;
                    origin[1] = placement.y;
                    dragging[0] = false;
                    ui.postDelayed(longPress[0], DRAG_LONG_PRESS_MS);
                    return false;
                case MotionEvent.ACTION_MOVE:
                    if (!dragging[0]) {
                        float dx = event.getRawX() - down[0];
                        float dy = event.getRawY() - down[1];
                        if (dx * dx + dy * dy > touchSlop * touchSlop) {
                            ui.removeCallbacks(longPress[0]);
                        }
                        return false;
                    }
                    Point size = new Point();
                    window.getDefaultDisplay().getRealSize(size);
                    placement.x = Math.max(0, Math.min(size.x - panel.getWidth(),
                            origin[0] + Math.round(event.getRawX() - down[0])));
                    placement.y = Math.max(0, Math.min(size.y - panel.getHeight(),
                            origin[1] + Math.round(event.getRawY() - down[1])));
                    window.updateViewLayout(panel, placement);
                    return true;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    ui.removeCallbacks(longPress[0]);
                    boolean wasDragging = dragging[0];
                    dragging[0] = false;
                    if (wasDragging) {
                        getSharedPreferences("assistant", MODE_PRIVATE).edit()
                                .putInt("overlay_x", placement.x)
                                .putInt("overlay_y", placement.y)
                                .apply();
                    }
                    return wasDragging;
                default:
                    return dragging[0];
            }
        });
    }

    private void button(LinearLayout row, String label, Runnable action) {
        Button button = new Button(this);
        button.setText(label);
        button.setTextSize(12);
        button.setMinWidth(0);
        button.setMinimumWidth(0);
        button.setPadding(0, 0, 0, 0);
        button.setAllCaps(false);
        button.setOnClickListener(v -> action.run());
        installDragTouch(button);
        row.addView(button, new LinearLayout.LayoutParams(0, dp(40), 1));
    }

    // --- capture -------------------------------------------------------------

    private void scan(boolean newGame) {
        long clickedAt = SystemClock.elapsedRealtime();
        if (busy) return;
        if (!newGame && !hasLocalOpening) {
            Log.w("CardCapture", "Start a game before capturing a turn");
            return;
        }
        busy = true;
        PendingCapture capture = new PendingCapture(newGame, clickedAt);
        pendingCapture = capture;
        try {
            if (reader == null) throw new IOException("录屏缓冲区不可用");
            // Clear a frame queued while the overlay was still visible.
            try (Image previous = reader.acquireLatestImage()) {
                capture.hideRequestedAtNs = System.nanoTime();
                setOverlaysVisible(false);
            }
            armFrameTimeout(capture, FRAME_TIMEOUT_MS);
        } catch (Exception error) {
            captureFailed(capture, error);
        }
    }

    private void setOverlaysVisible(boolean visible) {
        if (panel != null) panel.setVisibility(visible ? View.VISIBLE : View.INVISIBLE);
    }

    private void armFrameTimeout(PendingCapture capture, long timeoutMs) {
        capture.timeout = () -> {
            if (pendingCapture != capture) return;
            if (capture.recovered || reader == null || display == null) {
                captureFailed(capture, new IOException("录屏没有返回完整画面，请重新授权后重试"));
                return;
            }
            try {
                capture.recovered = true;
                Log.i("CardCapture", "No valid frame on existing Surface, reconnecting");
                replaceReader(reader.getWidth(), reader.getHeight(), false);
                armFrameTimeout(capture, RECOVERY_TIMEOUT_MS);
            } catch (Exception error) {
                captureFailed(capture, error);
            }
        };
        ui.postDelayed(capture.timeout, timeoutMs);
    }

    private void onFrameAvailable(ImageReader source) {
        if (source != reader) return;
        PendingCapture capture = pendingCapture;
        try (Image frame = source.acquireLatestImage()) {
            if (frame == null || capture == null) return;
            // The recovery reader was attached after hiding, so it has no pre-hide frames.
            if (!capture.recovered && frame.getTimestamp() < capture.hideRequestedAtNs) return;
            Image.Plane plane = frame.getPlanes()[0];
            int width = frame.getWidth(), height = frame.getHeight();
            int paddedWidth = plane.getRowStride() / plane.getPixelStride();
            Bitmap padded = Bitmap.createBitmap(paddedWidth, height, Bitmap.Config.ARGB_8888);
            Bitmap image = padded;
            byte[] jpeg;
            try {
                padded.copyPixelsFromBuffer(plane.getBuffer());
                if (paddedWidth != width) image = Bitmap.createBitmap(padded, 0, 0, width, height);
                if (isMostlyBlack(image)) return;
                long frameReadyMs = SystemClock.elapsedRealtime() - capture.clickedAt;
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                if (!image.compress(Bitmap.CompressFormat.JPEG, 90, bytes)) {
                    throw new IOException("截图编码失败");
                }
                jpeg = bytes.toByteArray();
                Log.i("CardCapture", "Valid frame in " + frameReadyMs
                        + " ms, surfaceReconnected=" + capture.recovered);
            } finally {
                if (image != padded) image.recycle();
                padded.recycle();
            }
            finishWaiting(capture);
            inspectLocal(jpeg, capture.newGame);
            request(jpeg, capture.clickedAt, capture.newGame);
        } catch (Exception error) {
            if (capture != null) captureFailed(capture, error);
            else Log.w("CardCapture", "Unable to drain preview frame", error);
        }
    }

    private void inspectLocal(byte[] jpeg, boolean opening) {
        if (opening) hasLocalOpening = false;
        localStatus.setText("手机正在识别…");
        localWorker.execute(() -> {
            long startedAt = SystemClock.elapsedRealtime();
            try {
                if (localDetector == null) localDetector = new LocalCardDetector(getApplicationContext());
                JSONObject result = new JSONObject(localDetector.capture(jpeg, opening));
                long elapsed = SystemClock.elapsedRealtime() - startedAt;
                ui.post(() -> {
                    busy = false;
                    if (panel == null) return;
                    JSONObject tracking = result.optJSONObject("tracking");
                    if (opening) hasLocalOpening = tracking != null && tracking.optBoolean("initialized");
                    showLocalTracking(result, tracking, elapsed);
                });
            } catch (Exception | LinkageError error) {
                Log.w("CardCapture", "Device recognition failed", error);
                ui.post(() -> {
                    busy = false;
                    if (panel != null) localStatus.setText("手机识别失败 · 请查看日志");
                });
            }
        });
    }

    private void showLocalTracking(JSONObject result, JSONObject tracking, long elapsed) {
        String status = result.optString("status");
        if (tracking == null || !tracking.optBoolean("initialized")) {
            localStatus.setText(status + " · " + elapsed + " ms");
            localDetails.setText("");
            return;
        }
        String level = rankLabel(tracking.optString("level"));
        localStatus.setText("级 " + level + " · 未见 " + tracking.optInt("unseen_total")
                + " 张 · " + elapsed + " ms");
        JSONObject unseen = tracking.optJSONObject("unseen");
        StringBuilder details = new StringBuilder();
        for (char rank : "AKQJT98765432".toCharArray()) {
            int total = 0;
            for (char suit : "SHCD".toCharArray()) total += unseen.optInt("" + suit + rank);
            details.append(rankLabel(String.valueOf(rank))).append(':').append(total).append("  ");
        }
        details.append("大王:").append(unseen.optInt("HR"))
                .append(" 小王:").append(unseen.optInt("SB"));
        JSONObject history = tracking.optJSONObject("history");
        String[] seats = {"self", "right", "opposite", "left"};
        String[] names = {"自己", "右家", "对家", "左家"};
        for (int i = 0; i < seats.length; i++) {
            JSONArray events = history.optJSONArray(seats[i]);
            if (events == null || events.length() == 0) continue;
            JSONObject event = events.optJSONObject(events.length() - 1);
            details.append("\n").append(names[i]).append(" · ").append(event.optInt("turn")).append("轮 ");
            JSONArray cards = event.optJSONArray("cards");
            if (cards != null && cards.length() > 0) {
                for (int j = 0; j < cards.length(); j++) details.append(cardLabel(cards.optString(j, ""))).append(' ');
            } else {
                String state = event.optString("status");
                details.append(state.equals("pass") ? "不出" : state.equals("pending") ? "待确认" : "未知");
            }
        }
        localDetails.setText(details);
    }

    private static String rankLabel(String rank) { return rank.equals("T") ? "10" : rank; }

    private static String cardLabel(String card) {
        if (card.equals("HR")) return "大王";
        if (card.equals("SB")) return "小王";
        if (card.length() != 2) return "?";
        int suit = "SHCD".indexOf(card.charAt(0));
        return suit < 0 ? "?" : "♠♥♣♦".substring(suit, suit + 1) + rankLabel(card.substring(1));
    }

    private void finishWaiting(PendingCapture capture) {
        if (capture.timeout != null) ui.removeCallbacks(capture.timeout);
        pendingCapture = null;
        setOverlaysVisible(true);
    }

    private void captureFailed(PendingCapture capture, Exception error) {
        finishWaiting(capture);
        busy = false;
        Log.w("CardCapture", "Capture failed", error);
        long elapsedMs = SystemClock.elapsedRealtime() - capture.clickedAt;
        worker.execute(() -> reportFailure(capture.newGame ? null : game, "screenshot", elapsedMs, error));
    }

    private static boolean isMostlyBlack(Bitmap image) {
        int black = 0;
        for (int y = 0; y < 12; y++) {
            for (int x = 0; x < 12; x++) {
                int pixel = image.getPixel((2 * x + 1) * image.getWidth() / 24,
                        (2 * y + 1) * image.getHeight() / 24);
                if (Color.red(pixel) < 12 && Color.green(pixel) < 12 && Color.blue(pixel) < 12) black++;
            }
        }
        return black >= 108;
    }

    private void request(byte[] body, long clickedAt, boolean opening) {
        worker.execute(() -> {
            if (opening) game = null;
            String captureGame = game;
            if (!opening && captureGame == null) return;
            String path = "/api/mobile/captures" + (opening ? "" : "?game=" + captureGame);
            HttpURLConnection link = null;
            try {
                link = (HttpURLConnection) new URL(origin + path).openConnection();
                link.setConnectTimeout(4000);
                link.setReadTimeout(5000);
                link.setRequestMethod("POST");
                link.setRequestProperty("Content-Type", "image/jpeg");
                link.setDoOutput(true);
                try (OutputStream out = link.getOutputStream()) { out.write(body); }
                int code = link.getResponseCode();
                long elapsedMs = SystemClock.elapsedRealtime() - clickedAt;
                boolean ok = code >= 200 && code < 300;
                JSONObject reply;
                try (InputStream stream = ok ? link.getInputStream() : link.getErrorStream()) {
                    if (stream == null) throw new IOException("分析服务没有返回结果");
                    reply = new JSONObject(new String(stream.readAllBytes(), StandardCharsets.UTF_8));
                }
                if (!ok) throw new IOException(reply.optString("detail", "请求失败"));
                Log.i("CardCapture", "Save acknowledged in " + elapsedMs + " ms, path=" + reply.optString("path"));
                game = reply.optString("game");
                reportTiming(reply, elapsedMs);
            } catch (Exception error) {
                long elapsedMs = SystemClock.elapsedRealtime() - clickedAt;
                Log.w("CardCapture", "Monitor upload failed", error);
                if (link != null) link.disconnect();
                reportFailure(captureGame, "save", elapsedMs, error);
            } finally { if (link != null) link.disconnect(); }
        });
    }

    private void reportFailure(String captureGame, String stage, long elapsedMs, Exception failure) {
        HttpURLConnection link = null;
        try {
            JSONObject report = new JSONObject();
            if (captureGame != null) report.put("game", captureGame);
            report.put("stage", stage);
            report.put("elapsed_ms", elapsedMs);
            String detail = failure.getMessage();
            if (detail == null || detail.isEmpty()) detail = failure.getClass().getSimpleName();
            report.put("error", detail.substring(0, Math.min(detail.length(), 500)));
            link = (HttpURLConnection) new URL(origin + "/api/mobile/captures/failure").openConnection();
            link.setRequestMethod("POST");
            link.setConnectTimeout(2000);
            link.setReadTimeout(2000);
            link.setRequestProperty("Content-Type", "application/json");
            link.setDoOutput(true);
            try (OutputStream out = link.getOutputStream()) {
                out.write(report.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = link.getResponseCode();
            if (code != 204) Log.w("CardCapture", "Failure report returned HTTP " + code);
        } catch (Exception error) {
            Log.w("CardCapture", "Unable to report capture failure", error);
        } finally {
            if (link != null) link.disconnect();
        }
    }

    private void reportTiming(JSONObject capture, long elapsedMs) {
        HttpURLConnection link = null;
        try {
            String path = "/api/mobile/captures/" + capture.getString("game") + "/"
                    + capture.getInt("turn") + "/timing?elapsed_ms=" + elapsedMs;
            link = (HttpURLConnection) new URL(origin + path).openConnection();
            link.setRequestMethod("POST");
            link.setConnectTimeout(2000);
            link.setReadTimeout(2000);
            int code = link.getResponseCode();
            if (code != 204) Log.w("CardCapture", "Timing upload returned HTTP " + code);
        } catch (Exception error) {
            Log.w("CardCapture", "Unable to upload timing", error);
        } finally {
            if (link != null) link.disconnect();
        }
    }

    @Override public void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        if (panel != null && window != null) window.removeView(panel);
        panel = null;
        if (display != null) { display.release(); display = null; }
        if (reader != null) { reader.close(); reader = null; }
        if (projection != null) { projection.stop(); projection = null; }
        worker.shutdownNow();
        localWorker.execute(() -> {
            if (localDetector == null) return;
            try {
                localDetector.close();
            } catch (Exception error) {
                Log.w("CardCapture", "Unable to close device model", error);
            }
        });
        localWorker.shutdown();
        super.onDestroy();
    }
}
