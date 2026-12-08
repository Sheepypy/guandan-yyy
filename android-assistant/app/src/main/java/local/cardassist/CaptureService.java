package local.cardassist;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.graphics.Rect;
import android.graphics.drawable.Drawable;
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
import android.widget.GridLayout;
import android.widget.LinearLayout;
import android.widget.Toast;

import java.util.HashMap;
import java.util.Map;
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

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ExecutorService localWorker = Executors.newSingleThreadExecutor();
    private LocalCardDetector localDetector;
    private GridLayout counterGrid;
    private LinearLayout seatsColumn;
    /** Last rendered unseen counts per column key, used to flash changed numbers. */
    private Map<String, Integer> prevUnseen;
    private boolean fullCounter;
    private JSONObject lastTracking;
    /** Address of the connected backend, or null while disconnected; read by the main page. */
    private static volatile String backend;
    private static volatile boolean running;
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
    private volatile boolean connected;
    private static final long FRAME_TIMEOUT_MS = 180;
    private static final long RETRY_BACKEND_MS = 8000;
    private static final long RECOVERY_TIMEOUT_MS = 600;
    private PendingCapture pendingCapture;

    // --- watchdog: frame-diff auto-capture ---------------------------------
    private static final int STATE_STANDBY = 0;
    private static final int STATE_IN_GAME = 1;
    /** Normalized table band covering the four play zones (see ZONES in played_card_corners.py). */
    private static final float TABLE_X0 = 0.10f, TABLE_X1 = 0.90f, TABLE_Y0 = 0.13f, TABLE_Y1 = 0.34f;
    /** Bottom hand strip, used only for the cheap "on a table" gate. */
    private static final float HAND_X0 = 0.08f, HAND_X1 = 0.92f, HAND_Y0 = 0.68f, HAND_Y1 = 0.92f;
    private static final int WATCHDOG_INTERVAL_MS = 80;
    // Calibrated on game_0003: a single card play flips >=4 of the 256 table
    // samples by >40 grey levels; static frames stay at 0-2.
    private static final int PIXEL_DIFF = 40;
    private static final int CHANGED_PIXEL_MIN = 4;
    private static final int STABLE_MS = 450;    // quiet this long after a change before capturing
    private static final int HAND_EDGE_MIN = 14; // horizontal-gradient floor that means "hand strip present"
    private static final long LEAVE_AFTER_MS = 3000;
    /** Central felt band; its green fraction separates a table (>=0.18) from menus/settlement (<=0.04). */
    private static final float CLOTH_X0 = 0.20f, CLOTH_X1 = 0.80f, CLOTH_Y0 = 0.40f, CLOTH_Y1 = 0.65f;
    private static final float TABLE_GREEN_MIN = 0.08f;
    private static final long OPENING_SETTLE_MS = 1200; // wait for the deal animation before recognizing

    private volatile int state = STATE_STANDBY;
    private volatile boolean paused;
    private int[] prevTable;
    private int[] prevHand;
    private long openingEdgeAt;
    private long lastWatchdogAt;
    private long tableDirtyAt;
    private boolean tableDirty;
    private long lastTableSeenAt;
    private volatile boolean tablePresent;
    private volatile float lastGreen;
    private volatile float lastBrightness;
    private long statusHoldUntil;
    private boolean wasHandPresent;
    private long openingCooldownUntil;
    private Button pauseButton;
    private TextView statusView;
    private View statusDot;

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
        running = true;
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
        panel.setPadding(dp(4), dp(3), dp(4), dp(3));
        GradientDrawable background = new GradientDrawable();
        background.setColor(Color.argb(180, 248, 248, 248));
        background.setCornerRadius(dp(8));
        background.setStroke(dp(1), Color.DKGRAY);
        panel.setBackground(background);

        LinearLayout statusRow = new LinearLayout(this);
        statusRow.setOrientation(LinearLayout.HORIZONTAL);
        statusRow.setGravity(Gravity.CENTER_VERTICAL);
        statusDot = new View(this);
        GradientDrawable dot = new GradientDrawable();
        dot.setShape(GradientDrawable.OVAL);
        dot.setColor(DOT_STANDBY);
        statusDot.setBackground(dot);
        statusRow.addView(statusDot, new LinearLayout.LayoutParams(dp(8), dp(8)));
        statusView = new TextView(this);
        statusView.setTextSize(10);
        statusView.setTextColor(INK);
        statusView.setGravity(Gravity.CENTER_VERTICAL);
        statusView.setIncludeFontPadding(false);
        LinearLayout.LayoutParams statusText = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        statusText.setMargins(dp(4), 0, 0, 0);
        statusRow.addView(statusView, statusText);
        panel.addView(statusRow);
        updateStatus();

        LinearLayout actions = new LinearLayout(this);
        button(actions, "开局", () -> { if (!busy) scan(true); });
        button(actions, "记牌", () -> {
            if (busy) return;
            if (!hasLocalOpening) {
                Toast.makeText(this, "请先开局或扫描手牌", Toast.LENGTH_SHORT).show();
                return;
            }
            scan(false);
        });
        pauseButton = button(actions, "暂停", this::togglePause);
        button(actions, "关闭", this::stopSelf);
        panel.addView(actions);

        LinearLayout counterRow = new LinearLayout(this);
        counterRow.setOrientation(LinearLayout.HORIZONTAL);
        counterRow.setGravity(Gravity.CENTER_VERTICAL);
        counterGrid = new GridLayout(this);
        counterGrid.setColumnCount(8);
        GradientDrawable frame = new GradientDrawable();
        frame.setColor(Color.TRANSPARENT);
        counterGrid.setBackground(frame);
        counterGrid.setPadding(0, 0, 0, 0);
        counterRow.addView(counterGrid);

        seatsColumn = new LinearLayout(this);
        seatsColumn.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable seatsBackground = new GradientDrawable();
        seatsBackground.setColor(Color.argb(140, 248, 248, 248));
        seatsBackground.setCornerRadius(dp(4));
        seatsBackground.setStroke(dp(1), CELL_LINE);
        seatsColumn.setBackground(seatsBackground);
        seatsColumn.setPadding(dp(3), dp(2), dp(3), dp(2));
        LinearLayout.LayoutParams seatsParams = new LinearLayout.LayoutParams(dp(34), -2);
        seatsParams.setMargins(dp(2), 0, 0, 0);
        counterRow.addView(seatsColumn, seatsParams);
        panel.addView(counterRow);
        // GridLayout is not clickable by itself; without this the touch listener
        // only sees ACTION_DOWN and the tap-to-toggle never fires.
        counterGrid.setClickable(true);
        installDragTouch(counterGrid, this::toggleCounter);
        renderCounter(null);

        // 8 cells × 23dp + seats column 65dp + panel padding 12dp
        // 8 cells × 21dp + seats 36dp + padding ≈ 212dp.
        Point size = new Point();
        window.getDefaultDisplay().getRealSize(size);
        SharedPreferences prefs = getSharedPreferences("assistant", MODE_PRIVATE);
        placement = new WindowManager.LayoutParams(dp(212), -2, OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT);
        placement.gravity = Gravity.TOP | Gravity.LEFT;
        if (prefs.getBoolean("placed_v3", false)) {
            placement.x = prefs.getInt("overlay_x", dp(6));
            placement.y = prefs.getInt("overlay_y", dp(6));
        } else {
            placement.x = Math.round(size.x * 0.205f);
            placement.y = Math.round(size.y * 0.02f);
            prefs.edit().putBoolean("placed_v3", true).apply();
        }

        panel.setClickable(true);
        installDragTouch(panel, null);
        window.addView(panel, placement);
        checkBackend();
    }

    private void checkBackend() {
        new Thread(() -> {
            String found = ServerFinder.find(getSharedPreferences("assistant", MODE_PRIVATE));
            ui.post(() -> {
                if (panel == null) return;
                if (found != null) {
                    origin = found;
                    getSharedPreferences("assistant", MODE_PRIVATE).edit().putString("server", found).apply();
                }
                setBackend(found != null);
            });
        }, "backend-finder").start();
    }

    private void setBackend(boolean ok) {
        connected = ok;
        backend = ok ? origin : null;
        ui.post(this::updateStatus);
        if (!ok) ui.postDelayed(this::checkBackend, RETRY_BACKEND_MS);
    }

    static String backend() { return backend; }

    static boolean isRunning() { return running; }

    private void installDragTouch(View target, Runnable onTap) {
        final float[] down = new float[2];
        final int[] origin = new int[2];
        final boolean[] dragging = new boolean[1];
        int touchSlop = ViewConfiguration.get(this).getScaledTouchSlop();

        target.setOnTouchListener((view, event) -> {
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    down[0] = event.getRawX();
                    down[1] = event.getRawY();
                    origin[0] = placement.x;
                    origin[1] = placement.y;
                    dragging[0] = false;
                    return false;
                case MotionEvent.ACTION_MOVE:
                    if (!dragging[0]) {
                        float dx = event.getRawX() - down[0];
                        float dy = event.getRawY() - down[1];
                        if (dx * dx + dy * dy < touchSlop * touchSlop) return false;
                        dragging[0] = true;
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
                    boolean wasDragging = dragging[0];
                    dragging[0] = false;
                    if (!wasDragging && onTap != null) {
                        onTap.run();
                        return false;
                    }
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

    private Button button(LinearLayout row, String label, Runnable action) {
        Button button = new Button(this);
        button.setText(label);
        button.setTextSize(10);
        button.setMinWidth(0);
        button.setMinimumWidth(0);
        button.setPadding(0, 0, 0, 0);
        button.setAllCaps(false);
        button.setOnClickListener(v -> action.run());
        installDragTouch(button, null);
        row.addView(button, new LinearLayout.LayoutParams(0, dp(24), 1));
        return button;
    }

    private void togglePause() {
        paused = !paused;
        if (paused) {
            tableDirty = false;
        } else {
            prevTable = null; // avoid a false capture from the frame gap while paused
        }
        if (pauseButton != null) pauseButton.setText(paused ? "继续" : "暂停");
        updateStatus();
        Log.i("CardCapture", paused ? "Watchdog paused" : "Watchdog resumed");
    }

    private void updateStatus() {
        if (statusView == null) return;
        if (SystemClock.elapsedRealtime() < statusHoldUntil) return; // keep a transient message
        String greenText = String.format(java.util.Locale.ROOT, " %.2f", lastGreen);
        String text;
        int dot;
        if (busy) {
            text = "识别中…";
            dot = DOT_BUSY;
        } else if (paused) {
            text = "已暂停";
            dot = DOT_PAUSED;
        } else if (!connected) {
            text = "后台未连接";
            dot = DOT_ERROR;
        } else if (state == STATE_IN_GAME) {
            text = "已开局" + greenText;
            dot = DOT_IN_GAME;
        } else if (tablePresent) {
            text = "对局中" + greenText;
            dot = DOT_IN_GAME;
        } else if (lastBrightness < 10) {
            text = "无信号";           // capture is black: target app not in front
            dot = DOT_STANDBY;
        } else {
            text = "非牌桌" + greenText; // picture present but no felt
            dot = DOT_STANDBY;
        }
        setStatus(text, dot);
    }

    private void setStatus(String text, int dotColor) {
        if (statusView != null) statusView.setText(text);
        if (statusDot != null && statusDot.getBackground() instanceof GradientDrawable) {
            ((GradientDrawable) statusDot.getBackground()).setColor(dotColor);
        }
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
        updateStatus();
        PendingCapture capture = new PendingCapture(newGame, clickedAt);
        pendingCapture = capture;
        try {
            if (reader == null) throw new IOException("录屏缓冲区不可用");
            // 单应用录屏下悬浮窗不在画面里，无需隐藏；只丢弃请求前的旧帧。
            try (Image previous = reader.acquireLatestImage()) {
                capture.hideRequestedAtNs = System.nanoTime();
            }
            armFrameTimeout(capture, FRAME_TIMEOUT_MS);
        } catch (Exception error) {
            captureFailed(capture, error);
        }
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
            if (frame == null) return;
            if (capture == null) {
                if (!busy && !paused) watchdogSample(frame);
                return;
            }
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
        if (opening) { hasLocalOpening = false; prevUnseen = null; }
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
                    if (opening) {
                        if (hasLocalOpening) {
                            state = STATE_IN_GAME;
                            lastTableSeenAt = SystemClock.elapsedRealtime();
                            prevTable = null;
                            tableDirty = false;
                            setStatus("已记录 27 张", DOT_IN_GAME);
                            statusHoldUntil = SystemClock.elapsedRealtime() + 1500;
                            ui.postDelayed(this::updateStatus, 1500);
                        } else {
                            state = STATE_STANDBY;
                            openingEdgeAt = 0;
                            openingCooldownUntil = SystemClock.elapsedRealtime() + 5000;
                            setStatus("未识别到牌桌", DOT_ERROR);
                            statusHoldUntil = SystemClock.elapsedRealtime() + 1600;
                            ui.postDelayed(this::updateStatus, 1600);
                        }
                    } else {
                        updateStatus();
                    }
                });
            } catch (Exception | LinkageError error) {
                Log.w("CardCapture", "Device recognition failed", error);
                ui.post(() -> {
                    busy = false;
                    setStatus("识别失败", DOT_ERROR);
                    ui.postDelayed(this::updateStatus, 1600);
                });
            }
        });
    }

    private void showLocalTracking(JSONObject result, JSONObject tracking, long elapsed) {
        if (tracking == null || !tracking.optBoolean("initialized")) {
            String status = result.optString("status");
            if (!status.isEmpty()) Toast.makeText(this, status, Toast.LENGTH_SHORT).show();
            renderCounter(null);
            return;
        }
        renderCounter(tracking);
    }

    private static final int INK = Color.rgb(0x18, 0x37, 0x2e);
    private static final int RED = Color.rgb(0xb5, 0x2c, 0x39);
    private static final int CELL_LINE = Color.rgb(0xdc, 0xe6, 0xdf);
    private static final int WILD_INK = Color.rgb(0x85, 0x53, 0x1c);
    private static final int WHITE_BG = Color.argb(200, 0xfb, 0xfc, 0xfb);
    private static final int BORDER_FLASH = Color.rgb(0xf0, 0x8c, 0x00);
    private static final int ORANGE = Color.rgb(0xd9, 0x6c, 0x00);
    private static final int GRAY = Color.rgb(0x8a, 0x94, 0x8e);
    private static final int WILD_MARK = Color.rgb(0xf0, 0xc8, 0x6e);
    private static final int DOT_STANDBY = Color.rgb(0x9e, 0x9e, 0x9e);
    private static final int DOT_IN_GAME = Color.rgb(0x2e, 0x8b, 0x57);
    private static final int DOT_PAUSED = Color.rgb(0xd9, 0x6c, 0x00);
    private static final int DOT_BUSY = Color.rgb(0x1e, 0x88, 0xe5);
    private static final int DOT_ERROR = Color.rgb(0xb5, 0x2c, 0x39);
    private static final String INVENTORY_RANKS = "AKQJT98765432";

    /** 简洁版 2×8: ♥ 大 小 A K Q J 10 / 9…2; 完整版 3×5: 大 小 A K Q / J 10 9 8 7 / 6…2. */
    private void renderCounter(JSONObject tracking) {
        lastTracking = tracking;
        counterGrid.removeAllViews();
        if (tracking == null) {
            renderSeats(null);
            return;
        }
        JSONObject unseen = tracking.optJSONObject("unseen");
        String level = tracking.optString("level");
        Map<String, Integer> current = new HashMap<>();
        for (char suit : "SHCD".toCharArray()) {
            for (char rank : INVENTORY_RANKS.toCharArray()) {
                current.put("" + suit + rank, unseen.optInt("" + suit + rank));
            }
        }
        current.put("wild", unseen.optInt("H" + level));
        current.put("HR", unseen.optInt("HR"));
        current.put("SB", unseen.optInt("SB"));
        counterGrid.setColumnCount(fullCounter ? 5 : 8);
        if (fullCounter) {
            String[] order = {"HR", "SB", "A", "K", "Q", "J", "T", "9", "8", "7", "6", "5", "4", "3", "2"};
            for (int i = 0; i < order.length; i++) {
                counterGrid.addView(fullCell(i / 5, i % 5, order[i], level, unseen, current));
            }
        } else {
            int wildCount = unseen.optInt("H" + level);
            counterGrid.addView(inventoryCell(0, 0, "♥", wildCount, WILD_INK, true, false, changed(current, "wild")));
            counterGrid.addView(inventoryCell(0, 1, "大", unseen.optInt("HR"), RED, false, false, changed(current, "HR")));
            counterGrid.addView(inventoryCell(0, 2, "小", unseen.optInt("SB"), INK, false, false, changed(current, "SB")));
            int column = 3;
            for (char rank : INVENTORY_RANKS.toCharArray()) {
                boolean isLevel = String.valueOf(rank).equals(level);
                // Same split as the backend: the heart level card lives in the ♥ cell,
                // the other three suits stay in the rank column.
                int total = 0;
                for (char suit : "SHCD".toCharArray()) {
                    if (isLevel && suit == 'H') continue;
                    total += unseen.optInt("" + suit + rank);
                }
                String key = "rank:" + rank;
                current.put(key, total);
                counterGrid.addView(inventoryCell(column / 8, column % 8, rankLabel(String.valueOf(rank)), total, INK, false, isLevel, changed(current, key)));
                column++;
            }
        }
        prevUnseen = current;
        renderSeats(tracking.optJSONObject("history"));
    }

    private void toggleCounter() {
        fullCounter = !fullCounter;
        if (panel != null && placement != null) {
            placement.width = dp(fullCounter ? 274 : 212);
            window.updateViewLayout(panel, placement);
        }
        renderCounter(lastTracking);
    }

    /** Full counter cell: rank on top, then the four suit counts; jokers show a single count. */
    private View fullCell(int row, int column, String rank, String level, JSONObject unseen,
                          Map<String, Integer> current) {
        boolean isJoker = rank.equals("HR") || rank.equals("SB");
        boolean isLevel = !isJoker && rank.equals(level);
        boolean changedAny = isJoker ? changed(current, rank) : anySuitChanged(current, rank);
        LinearLayout cell = new LinearLayout(this);
        cell.setOrientation(LinearLayout.VERTICAL);
        cell.setBackground(cellBackground(false, isLevel, changedAny));
        GridLayout.LayoutParams placement = new GridLayout.LayoutParams(
                GridLayout.spec(row), GridLayout.spec(column));
        placement.width = dp(44);
        placement.height = dp(28);
        placement.setMargins(dp(1), dp(1), dp(1), dp(1));
        cell.setLayoutParams(placement);

        TextView label = new TextView(this);
        label.setText(isJoker ? (rank.equals("HR") ? "大" : "小") : rankLabel(rank));
        label.setTextSize(8);
        label.setTypeface(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD);
        label.setTextColor(rank.equals("HR") ? RED : INK);
        label.setGravity(Gravity.CENTER);
        label.setIncludeFontPadding(false);
        cell.addView(label, new LinearLayout.LayoutParams(-1, 0, 1));

        if (isJoker) {
            int amount = unseen.optInt(rank);
            cell.addView(flashableCount(amount, 12), new LinearLayout.LayoutParams(-1, 0, 2));
            return cell;
        }

        LinearLayout suits = new LinearLayout(this);
        suits.setOrientation(LinearLayout.HORIZONTAL);
        for (char suit : "SHCD".toCharArray()) {
            String code = "" + suit + rank;
            LinearLayout sub = new LinearLayout(this);
            sub.setOrientation(LinearLayout.VERTICAL);
            if (code.equals("H" + level)) sub.setBackgroundColor(WILD_MARK);
            int suitIndex = "SHCD".indexOf(suit);
            TextView symbol = new TextView(this);
            symbol.setText("♠♥♣♦".substring(suitIndex, suitIndex + 1));
            symbol.setTextSize(6);
            symbol.setTextColor("HD".indexOf(suit) >= 0 ? RED : INK);
            symbol.setGravity(Gravity.CENTER);
            symbol.setIncludeFontPadding(false);
            sub.addView(symbol, new LinearLayout.LayoutParams(-1, 0, 1));
            sub.addView(flashableCount(unseen.optInt(code), 9),
                    new LinearLayout.LayoutParams(-1, 0, 2));
            suits.addView(sub, new LinearLayout.LayoutParams(0, -1, 1));
        }
        cell.addView(suits, new LinearLayout.LayoutParams(-1, 0, 2));
        return cell;
    }

    private boolean anySuitChanged(Map<String, Integer> current, String rank) {
        for (char suit : "SHCD".toCharArray()) {
            if (changed(current, "" + suit + rank)) return true;
        }
        return false;
    }

    private TextView flashableCount(int amount, int sizeSp) {
        TextView qty = new TextView(this);
        qty.setText(String.valueOf(amount));
        qty.setTextSize(sizeSp);
        qty.setTypeface(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD);
        qty.setTextColor(qtyColor(amount));
        qty.setGravity(Gravity.CENTER);
        qty.setIncludeFontPadding(false);
        return qty;
    }

    private static int qtyColor(int amount) { return amount == 0 ? GRAY : amount < 4 ? ORANGE : RED; }

    private boolean changed(Map<String, Integer> current, String key) {
        Integer previous = prevUnseen == null ? null : prevUnseen.get(key);
        Integer value = current.get(key);
        return previous != null && value != null && !previous.equals(value);
    }

    private View inventoryCell(int row, int column, String label, int amount, int labelColor,
                               boolean wild, boolean level, boolean changed) {
        LinearLayout cell = new LinearLayout(this);
        cell.setOrientation(LinearLayout.VERTICAL);
        cell.setBackground(cellBackground(wild, level, changed));
        GridLayout.LayoutParams placement = new GridLayout.LayoutParams(
                GridLayout.spec(row), GridLayout.spec(column));
        placement.width = dp(19);
        placement.height = dp(24);
        placement.setMargins(dp(1), dp(1), dp(1), dp(1));
        cell.setLayoutParams(placement);

        TextView rank = new TextView(this);
        rank.setText(label);
        rank.setTextSize(8);
        rank.setTypeface(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD);
        rank.setTextColor(labelColor);
        rank.setGravity(Gravity.CENTER);
        rank.setIncludeFontPadding(false);
        cell.addView(rank, new LinearLayout.LayoutParams(-1, 0, 1));

        View line = new View(this);
        line.setBackgroundColor(CELL_LINE);
        cell.addView(line, new LinearLayout.LayoutParams(-1, dp(1)));

        TextView qty = new TextView(this);
        qty.setText(String.valueOf(amount));
        qty.setTextSize(10);
        qty.setTypeface(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD);
        qty.setTextColor(qtyColor(amount));
        qty.setGravity(Gravity.CENTER);
        qty.setIncludeFontPadding(false);
        cell.addView(qty, new LinearLayout.LayoutParams(-1, 0, 1));
        return cell;
    }

    /** All cells share the same white fill; the level card keeps its corner mark. */
    private Drawable cellBackground(boolean wild, boolean level, boolean changed) {
        GradientDrawable base = new GradientDrawable();
        base.setColor(WHITE_BG);
        base.setCornerRadius(dp(2));
        base.setStroke(dp(1), changed ? BORDER_FLASH : CELL_LINE);
        if (!level) return base;
        return new Drawable() {
            @Override protected void onBoundsChange(Rect bounds) {
                // setBackground only bounds the wrapper; forward it or base draws at 0×0.
                base.setBounds(bounds);
            }
            @Override public void draw(Canvas canvas) {
                base.draw(canvas);
                Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
                paint.setColor(Color.BLACK);
                int right = getBounds().right, top = getBounds().top, size = dp(6);
                Path mark = new Path();
                mark.moveTo(right - size, top);
                mark.lineTo(right, top);
                mark.lineTo(right, top + size);
                mark.close();
                canvas.drawPath(mark, paint);
            }
            @Override public void setAlpha(int alpha) { base.setAlpha(alpha); }
            @Override public void setColorFilter(ColorFilter filter) { base.setColorFilter(filter); }
            @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
        };
    }

    /** Other players' remaining cards, one column at the right: 上家 / 对家 / 下家. */
    private void renderSeats(JSONObject history) {
        seatsColumn.removeAllViews();
        String[] seats = {"left", "opposite", "right"};
        String[] names = {"上", "对", "下"};
        for (int i = 0; i < seats.length; i++) {
            TextView row = new TextView(this);
            row.setTextSize(9);
            row.setTextColor(INK);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setText(names[i] + ":" + remaining(history, seats[i]));
            row.setSingleLine(true);
            row.setIncludeFontPadding(false);
            seatsColumn.addView(row, new LinearLayout.LayoutParams(-1, dp(14)));
        }
    }

    private static String remaining(JSONObject history, String seat) {
        JSONArray events = history == null ? null : history.optJSONArray(seat);
        if (events == null) return "—";
        int played = 0;
        for (int i = 0; i < events.length(); i++) {
            JSONObject event = events.optJSONObject(i);
            String state = event.optString("status");
            if (!state.equals("played") && !state.equals("partial")) continue;
            JSONArray cards = event.optJSONArray("cards");
            if (cards != null) played += cards.length();
        }
        return String.valueOf(Math.max(0, 27 - played));
    }

    private static String rankLabel(String rank) { return rank.equals("T") ? "10" : rank; }

    private void finishWaiting(PendingCapture capture) {
        if (capture.timeout != null) ui.removeCallbacks(capture.timeout);
        pendingCapture = null;
        prevTable = null; // rebaseline so the post-capture frame is not seen as a change
    }

    private void captureFailed(PendingCapture capture, Exception error) {
        finishWaiting(capture);
        busy = false;
        Log.w("CardCapture", "Capture failed", error);
        long elapsedMs = SystemClock.elapsedRealtime() - capture.clickedAt;
        worker.execute(() -> reportFailure(capture.newGame ? null : game, "screenshot", elapsedMs, error));
    }

    // --- watchdog: frame-diff auto-capture ---------------------------------

    /** Runs on every frame while idle; cheap, no model, no capture, no upload. */
    private void watchdogSample(Image frame) {
        long now = SystemClock.elapsedRealtime();
        if (now - lastWatchdogAt < WATCHDOG_INTERVAL_MS) return;
        lastWatchdogAt = now;
        Image.Plane plane = frame.getPlanes()[0];
        int width = frame.getWidth(), height = frame.getHeight();
        int rowStride = plane.getRowStride(), pixelStride = plane.getPixelStride();
        int[] table = sampleBand(plane, width, height, rowStride, pixelStride,
                TABLE_X0, TABLE_X1, TABLE_Y0, TABLE_Y1, 32, 8, null);
        int[] hand = sampleBand(plane, width, height, rowStride, pixelStride,
                HAND_X0, HAND_X1, HAND_Y0, HAND_Y1, 40, 5, null);
        int changed = countChanged(prevTable, table, PIXEL_DIFF);
        prevTable = table;
        int handEdge = meanHorizontalGradient(hand, 40);

        // Stage 1: is this a table at all? The green felt is the decisive feature
        // (table >=0.18, menus/settlement <=0.04, desktop 0.0).
        sampleFelt(plane, width, height, rowStride, pixelStride);
        float green = lastGreen;
        boolean tableNow = green >= TABLE_GREEN_MIN;
        tablePresent = tableNow;
        if (tableNow) lastTableSeenAt = now;
        updateStatus();

        if (state == STATE_STANDBY) {
            // Stage 2: on a table, wait for the hand strip to appear and settle.
            // Auto-opening can be switched off on the main page; the manual button always works.
            boolean autoOpening = getSharedPreferences("assistant", MODE_PRIVATE)
                    .getBoolean("auto_opening", true);
            boolean handPresent = tableNow && handEdge >= HAND_EDGE_MIN;
            int handChanged = countChanged(prevHand, hand, PIXEL_DIFF);
            prevHand = hand;
            if (autoOpening && handPresent && !wasHandPresent && now > openingCooldownUntil) {
                openingEdgeAt = now;
                Log.i("CardCapture", "Hand strip appeared on table, waiting for settle (green=" + green + ")");
            }
            wasHandPresent = handPresent;
            if (openingEdgeAt > 0 && handPresent && handChanged < CHANGED_PIXEL_MIN
                    && now - openingEdgeAt > OPENING_SETTLE_MS) {
                openingEdgeAt = 0;
                Log.i("CardCapture", "Opening settled, capturing");
                scan(true);
            }
            if ((now & 0x7FF) < WATCHDOG_INTERVAL_MS) { // occasional calibration log
                Log.i("CardCapture", "standby green=" + green + " handEdge=" + handEdge
                        + " handChanged=" + handChanged);
            }
            return;
        }

        // In game: leave when the felt disappears for a while (settlement/menu).
        if (!tableNow && now - lastTableSeenAt > LEAVE_AFTER_MS) {
            leaveGame();
            return;
        }

        if (changed >= CHANGED_PIXEL_MIN) {
            tableDirty = true;
            tableDirtyAt = now;
        } else if (tableDirty && changed < CHANGED_PIXEL_MIN && now - tableDirtyAt > STABLE_MS) {
            tableDirty = false;
            Log.i("CardCapture", "Auto-capturing settled table change (changed=" + changed + ")");
            scan(false);
        }
    }

    /** Fraction of sampled central-felt pixels that are the green tablecloth, plus mean brightness. */
    private void sampleFelt(Image.Plane plane, int width, int height, int rowStride, int pixelStride) {
        java.nio.ByteBuffer buffer = plane.getBuffer();
        int capacity = buffer.capacity();
        int green = 0, total = 0;
        long bright = 0;
        for (int r = 0; r < 6; r++) {
            int y = Math.round(height * (CLOTH_Y0 + (CLOTH_Y1 - CLOTH_Y0) * (r + 0.5f) / 6));
            for (int c = 0; c < 24; c++) {
                int x = Math.round(width * (CLOTH_X0 + (CLOTH_X1 - CLOTH_X0) * (c + 0.5f) / 24));
                int offset = y * rowStride + x * pixelStride;
                if (offset + 2 >= capacity) continue;
                int r8 = buffer.get(offset) & 0xFF;
                int g8 = buffer.get(offset + 1) & 0xFF;
                int b8 = buffer.get(offset + 2) & 0xFF;
                if (isFeltGreen(r8, g8, b8)) green++;
                bright += Math.max(r8, Math.max(g8, b8));
                total++;
            }
        }
        lastGreen = total == 0 ? 0f : (float) green / total;
        lastBrightness = total == 0 ? 0f : (float) bright / total;
    }

    /** HSV test for the felt: hue 70..200 deg (the live felt is teal ~175),
     *  saturation >= 45/255, value >= 100. */
    private static boolean isFeltGreen(int r, int g, int b) {
        int max = Math.max(r, Math.max(g, b));
        int min = Math.min(r, Math.min(g, b));
        if (max < 100 || max == 0) return false;
        int diff = max - min;
        if (diff * 255 / max < 45) return false;
        float hue;
        if (max == r) hue = 60f * (((g - b) / (float) diff) % 6f);
        else if (max == g) hue = 60f * ((b - r) / (float) diff + 2f);
        else hue = 60f * ((r - g) / (float) diff + 4f);
        if (hue < 0) hue += 360f;
        return hue >= 70f && hue <= 200f;
    }

    /** Downsample a normalized band into a grayscale signature without building a full Bitmap. */
    private static int[] sampleBand(Image.Plane plane, int width, int height, int rowStride,
                                    int pixelStride, float x0, float x1, float y0, float y1,
                                    int cols, int rows, Rect excluded) {
        java.nio.ByteBuffer buffer = plane.getBuffer();
        int capacity = buffer.capacity();
        int[] signature = new int[cols * rows];
        int i = 0;
        for (int r = 0; r < rows; r++) {
            int y = Math.round(height * (y0 + (y1 - y0) * (r + 0.5f) / rows));
            for (int c = 0; c < cols; c++) {
                int x = Math.round(width * (x0 + (x1 - x0) * (c + 0.5f) / cols));
                if (excluded != null && !excluded.isEmpty() && excluded.contains(x, y)) {
                    signature[i++] = 0; // overlay area: masked so its show/hide never counts as a change
                    continue;
                }
                int offset = y * rowStride + x * pixelStride;
                if (offset + 2 >= capacity) { signature[i++] = 0; continue; }
                int r8 = buffer.get(offset) & 0xFF;
                int g8 = buffer.get(offset + 1) & 0xFF;
                int b8 = buffer.get(offset + 2) & 0xFF;
                signature[i++] = (r8 + g8 + b8) / 3;
            }
        }
        return signature;
    }

    private static int countChanged(int[] a, int[] b, int threshold) {
        if (a == null || b == null || a.length != b.length) return Integer.MAX_VALUE;
        int count = 0;
        for (int i = 0; i < a.length; i++) {
            if (Math.abs(a[i] - b[i]) > threshold) count++;
        }
        return count;
    }

    private static int meanHorizontalGradient(int[] signature, int cols) {
        if (signature == null || signature.length < cols) return 0;
        long sum = 0;
        int rows = signature.length / cols;
        for (int r = 0; r < rows; r++) {
            for (int c = 1; c < cols; c++) {
                sum += Math.abs(signature[r * cols + c] - signature[r * cols + c - 1]);
            }
        }
        return (int) (sum / (rows * (cols - 1)));
    }

    private void leaveGame() {
        state = STATE_STANDBY;
        tableDirty = false;
        prevTable = null;
        prevHand = null;
        openingEdgeAt = 0;
        wasHandPresent = false;
        ui.post(this::updateStatus);
        Log.i("CardCapture", "Left the table, back to standby");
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
                setBackend(true);
                reportTiming(reply, elapsedMs);
            } catch (Exception error) {
                long elapsedMs = SystemClock.elapsedRealtime() - clickedAt;
                Log.w("CardCapture", "Monitor upload failed", error);
                setBackend(false);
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
        running = false;
        backend = null;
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
