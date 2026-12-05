package local.cardassist;

import android.app.AlertDialog;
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
import android.text.InputType;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class CaptureService extends Service {
    private static final int OVERLAY = WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private WindowManager window;
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private LinearLayout panel;
    private WindowManager.LayoutParams placement;
    private TextView status;
    private TextView advice;
    private AlertDialog editor;
    private JSONObject position;
    private String detectedHand = "", detectedTable = "";
    private String origin = "http://127.0.0.1:8013";
    private boolean busy;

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
            android.widget.Toast.makeText(this, "无法开启录屏：" + error.getMessage(),
                    android.widget.Toast.LENGTH_LONG).show();
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private int density() { return getResources().getDisplayMetrics().densityDpi; }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private void prepareReader(int width, int height) {
        reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 3);
        reader.setOnImageAvailableListener(source -> {
            if (!busy) {
                Image image = source.acquireLatestImage();
                if (image != null) image.close();
            }
        }, ui);
    }

    private void resize(int width, int height) {
        if (reader == null || (reader.getWidth() == width && reader.getHeight() == height)) return;
        ImageReader previous = reader;
        prepareReader(width, height);
        if (display != null) {
            display.resize(width, height, density());
            display.setSurface(reader.getSurface());
        }
        previous.close();
    }

    private void showPanel() {
        panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(10), dp(6), dp(10), dp(8));
        GradientDrawable background = new GradientDrawable();
        background.setColor(Color.rgb(248, 248, 248));
        background.setCornerRadius(dp(8));
        background.setStroke(dp(1), Color.DKGRAY);
        panel.setBackground(background);

        TextView title = new TextView(this);
        title.setText("牌桌助手 · 拖动");
        title.setTextColor(Color.BLACK);
        title.setTextSize(13);
        panel.addView(title);

        status = new TextView(this);
        status.setTextColor(Color.BLACK);
        status.setTextSize(12);
        status.setText("扫描识别，或手动记牌");
        panel.addView(status);

        advice = new TextView(this);
        advice.setTextColor(Color.BLACK);
        advice.setTextSize(13);
        advice.setPadding(0, dp(4), 0, 0);
        panel.addView(advice);

        LinearLayout actions = new LinearLayout(this);
        button(actions, "扫描", this::scan);
        button(actions, "记牌", this::edit);
        button(actions, "推荐", this::score);
        button(actions, "关闭", this::stopSelf);
        panel.addView(actions);

        placement = new WindowManager.LayoutParams(dp(320), -2, OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT);
        placement.gravity = Gravity.TOP | Gravity.LEFT;
        placement.x = dp(6);
        placement.y = dp(64);

        title.setOnTouchListener(new View.OnTouchListener() {
            float x, y; int left, top;
            @Override public boolean onTouch(View v, MotionEvent event) {
                if (event.getAction() == MotionEvent.ACTION_DOWN) {
                    x = event.getRawX(); y = event.getRawY(); left = placement.x; top = placement.y;
                } else if (event.getAction() == MotionEvent.ACTION_MOVE) {
                    placement.x = left + Math.round(event.getRawX() - x);
                    placement.y = top + Math.round(event.getRawY() - y);
                    window.updateViewLayout(panel, placement);
                }
                return true;
            }
        });
        window.addView(panel, placement);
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
        row.addView(button, new LinearLayout.LayoutParams(0, dp(40), 1));
    }

    // --- capture -------------------------------------------------------------

    private void scan() {
        if (busy) return;
        busy = true;
        status.setText("正在识别…");
        setOverlaysVisible(false);
        ui.postDelayed(this::captureFrame, 320);
    }

    private void setOverlaysVisible(boolean visible) {
        if (panel != null) panel.setVisibility(visible ? View.VISIBLE : View.INVISIBLE);
        if (editor != null && editor.isShowing()) {
            if (visible) editor.show(); else editor.hide();
        }
    }

    private void captureFrame() {
        try {
            if (reader == null) throw new IOException("暂时没有录屏画面");
            try (Image frame = reader.acquireLatestImage()) {
                if (frame == null) throw new IOException("暂时没有录屏画面，请停留牌桌再扫描");
                Image.Plane plane = frame.getPlanes()[0];
                int width = frame.getWidth(), height = frame.getHeight();
                int pixelStride = plane.getPixelStride();
                int rowStride = plane.getRowStride();
                int paddedWidth = rowStride / pixelStride;
                Bitmap padded = Bitmap.createBitmap(paddedWidth, height, Bitmap.Config.ARGB_8888);
                padded.copyPixelsFromBuffer(plane.getBuffer());
                Bitmap image = paddedWidth == width ? padded
                        : Bitmap.createBitmap(padded, 0, 0, width, height);
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                image.compress(Bitmap.CompressFormat.JPEG, 90, bytes);
                if (image != padded) image.recycle();
                padded.recycle();
                setOverlaysVisible(true);
                request("/recognize", "image/jpeg", bytes.toByteArray(), this::showScan);
            }
        } catch (Exception error) {
            setOverlaysVisible(true);
            busy = false;
            status.setText("识别失败：" + error.getMessage());
        }
    }

    private void showScan(JSONObject result) throws JSONException {
        detectedHand = join(result.getJSONArray("hand"));
        detectedTable = join(result.getJSONArray("table"));
        int handCount = result.getJSONArray("hand").length();
        if (handCount == 0) {
            status.setText("没有识别到手牌，请确认牌桌完整显示后重扫。");
            return;
        }
        status.setText("识别到手牌 " + handCount + " 张，请核对。");
        edit();
    }

    // --- position editor -----------------------------------------------------

    private void edit() {
        if (busy || editor != null) return;
        LinearLayout fields = new LinearLayout(this);
        fields.setOrientation(LinearLayout.VERTICAL);
        fields.setPadding(dp(16), 0, dp(16), 0);
        EditText hand = field(fields, "你的起手牌（S 黑桃、H 红桃、C 梅花、D 方块，10 写作 T；空格分隔）",
                position == null ? detectedHand : join(position.optJSONArray("initial_hand")), 3);
        if (!detectedHand.isEmpty()) {
            TextView found = new TextView(this);
            found.setText("本次识别手牌：" + detectedHand +
                    (detectedTable.isEmpty() ? "" : "\n桌面候选：" + detectedTable));
            found.setTextIsSelectable(true);
            fields.addView(found);
            LinearLayout use = new LinearLayout(this);
            button(use, "填入起手牌", () -> hand.setText(detectedHand));
            fields.addView(use);
        }
        EditText rank = field(fields, "级牌（2–A，10 写作 T）",
                position == null ? "2" : position.optString("level", "2"), 1);
        EditText first = field(fields, "本副首出座位（你 0、下家 1、对家 2、上家 3）",
                position == null ? "0" : position.optString("first", "0"), 1);
        EditText history = field(fields, "按行动顺序逐行记：座位: 出的牌。例 1: S3 H3 ／ 2: -（不出）",
                historyText(), 6);
        EditText counts = field(fields, "三家剩牌数（座位 1、2、3，未知写 ?）",
                position == null ? "? ? ?" : join(position.optJSONArray("observed_counts")).replace("null", "?"), 1);
        TextView error = new TextView(this);
        error.setTextColor(Color.rgb(180, 30, 30));
        fields.addView(error);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(fields);
        editor = new AlertDialog.Builder(this).setTitle("核对当前牌局").setView(scroll)
                .setNegativeButton("取消", null).setPositiveButton("保存", null).create();
        if (editor.getWindow() != null) editor.getWindow().setType(OVERLAY);
        editor.setOnDismissListener(d -> editor = null);
        editor.show();
        if (editor.getWindow() != null) {
            editor.getWindow().setLayout((int) (getResources().getDisplayMetrics().widthPixels * 0.92f),
                    WindowManager.LayoutParams.WRAP_CONTENT);
        }
        editor.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            try {
                JSONObject updated = new JSONObject();
                updated.put("level", rank.getText().toString().trim().toUpperCase(Locale.ROOT).replace("10", "T"));
                updated.put("first", Integer.parseInt(first.getText().toString().trim()));
                JSONArray initial = cards(hand.getText().toString());
                if (initial.length() != 27) {
                    throw new IllegalArgumentException("起手牌须为 27 张，当前 " + initial.length() + " 张");
                }
                updated.put("initial_hand", initial);
                JSONArray rows = new JSONArray();
                for (String line : history.getText().toString().split("\\n")) {
                    if (line.isBlank()) continue;
                    String[] split = line.split("[:：]", 2);
                    if (split.length != 2) throw new IllegalArgumentException("请用“座位: 出牌”格式");
                    rows.put(new JSONObject().put("seat", Integer.parseInt(split[0].trim()))
                            .put("cards", cards(split[1])));
                }
                updated.put("history", rows);
                JSONArray observed = new JSONArray();
                String[] parts = counts.getText().toString().trim().split("\\s+");
                if (parts.length != 3) throw new IllegalArgumentException("请填三家剩牌数（未知写 ?）");
                for (String part : parts) {
                    observed.put(part.equals("?") ? JSONObject.NULL : Integer.parseInt(part));
                }
                updated.put("observed_counts", observed);
                position = updated;
                status.setText("记录已保存，轮到你时点“推荐”。");
                editor.dismiss();
            } catch (Exception ex) { error.setText(ex.getMessage()); }
        });
    }

    private EditText field(LinearLayout fields, String label, String value, int lines) {
        TextView hint = new TextView(this);
        hint.setText(label);
        hint.setTextSize(13);
        hint.setPadding(0, dp(8), 0, 0);
        fields.addView(hint);
        EditText edit = new EditText(this);
        edit.setText(value);
        edit.setTextSize(14);
        edit.setMinLines(lines);
        edit.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        fields.addView(edit);
        return edit;
    }

    private String historyText() {
        if (position == null) return "";
        JSONArray entries = position.optJSONArray("history");
        StringBuilder text = new StringBuilder();
        for (int i = 0; entries != null && i < entries.length(); i++) {
            JSONObject row = entries.optJSONObject(i);
            String cards = join(row.optJSONArray("cards"));
            text.append(row.optInt("seat")).append(": ").append(cards.isEmpty() ? "-" : cards).append('\n');
        }
        return text.toString();
    }

    private static JSONArray cards(String text) {
        JSONArray result = new JSONArray();
        for (String token : text.trim().toUpperCase(Locale.ROOT).split("[\\s,，]+")) {
            if (!token.isEmpty() && !token.equals("-")) result.put(token.replace("10", "T"));
        }
        return result;
    }

    private static String join(JSONArray values) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; values != null && i < values.length(); i++) {
            if (i > 0) out.append(' ');
            out.append(values.optString(i, "null"));
        }
        return out.toString();
    }

    // --- scoring -------------------------------------------------------------

    private void score() {
        if (busy) return;
        if (position == null) {
            status.setText("先点“扫描”或“记牌”录入牌局。");
            edit();
            return;
        }
        busy = true;
        status.setText("正在模拟不同出牌…");
        advice.setText("");
        request("/score", "application/json", position.toString().getBytes(StandardCharsets.UTF_8), result -> {
            JSONArray choices = result.getJSONArray("recommendations");
            status.setText("推算剩牌 你/下/对/上：" + join(result.getJSONArray("counts")));
            StringBuilder text = new StringBuilder();
            for (int i = 0; i < choices.length(); i++) {
                JSONObject choice = choices.getJSONObject(i);
                String cards = join(choice.getJSONArray("cards"));
                text.append(i + 1).append(". ").append(cards.isEmpty() ? "不出" : cards)
                        .append(String.format(Locale.ROOT, "  %+.2f", choice.getDouble("expected_score")))
                        .append(String.format(Locale.ROOT, "  胜率 %.0f%%", choice.optDouble("win_probability", 0) * 100))
                        .append('\n');
            }
            advice.setText(text.toString().trim());
        });
    }

    private interface Response { void accept(JSONObject result) throws JSONException; }

    private void request(String path, String media, byte[] body, Response done) {
        worker.execute(() -> {
            HttpURLConnection link = null;
            try {
                link = (HttpURLConnection) new URL(origin + path).openConnection();
                link.setConnectTimeout(4000);
                link.setReadTimeout(60000);
                link.setRequestMethod("POST");
                link.setRequestProperty("Content-Type", media);
                link.setDoOutput(true);
                try (OutputStream out = link.getOutputStream()) { out.write(body); }
                boolean ok = link.getResponseCode() < 400;
                JSONObject reply;
                try (InputStream stream = ok ? link.getInputStream() : link.getErrorStream()) {
                    if (stream == null) throw new IOException("分析服务没有返回结果");
                    reply = new JSONObject(new String(stream.readAllBytes(), StandardCharsets.UTF_8));
                }
                if (!ok) throw new IOException(reply.optString("detail", "请求失败"));
                ui.post(() -> {
                    busy = false;
                    if (panel == null) return;
                    setOverlaysVisible(true);
                    try { done.accept(reply); }
                    catch (JSONException ex) { status.setText("分析结果无法读取"); }
                });
            } catch (Exception error) {
                ui.post(() -> {
                    busy = false;
                    if (panel == null) return;
                    setOverlaysVisible(true);
                    status.setText("分析失败：" + error.getMessage());
                });
            } finally { if (link != null) link.disconnect(); }
        });
    }

    @Override public void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        if (editor != null) editor.dismiss();
        if (panel != null && window != null) window.removeView(panel);
        panel = null;
        if (display != null) { display.release(); display = null; }
        if (reader != null) { reader.close(); reader = null; }
        if (projection != null) { projection.stop(); projection = null; }
        worker.shutdownNow();
        super.onDestroy();
    }
}
