package local.cardassist;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionManager;
import android.media.projection.MediaProjectionConfig;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.concurrent.atomic.AtomicBoolean;

public final class MainActivity extends Activity {
    private static final int REQUEST_CAPTURE = 42;
    private static final int REQUEST_NOTIFICATIONS = 43;
    private EditText server;
    private TextView status;
    private TextView backendStatus;
    private Button start;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final AtomicBoolean probing = new AtomicBoolean();
    private final Runnable backendRefresh = new Runnable() {
        @Override public void run() {
            refreshBackend();
            handler.postDelayed(this, 5000);
        }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(20);
        root.setPadding(pad, dp(44), pad, pad);

        TextView title = new TextView(this);
        title.setText("牌桌助手");
        title.setTextSize(26);
        title.setGravity(Gravity.START);
        root.addView(title);

        TextView help = new TextView(this);
        help.setText("悬浮窗在手机上识别手牌并记牌，同时把截图上传到电脑后台。\n\n"
                + "1. 电脑双击 guandan-nn 的 start-monitor.bat 启动后台；\n"
                + "2. 手机 USB 连接电脑后，点“测试连接”会自动找到后台（Wi-Fi 同一局域网也可自动发现），无需手填地址；\n"
                + "3. 开启悬浮窗权限并允许录屏，录屏授权弹窗里请选择「单个应用」并选中游戏；\n"
                + "4. 返回游戏，发牌后点“开局”，轮到自己时点“记牌”。\n\n"
                + "悬浮窗只显示记牌器（级牌、未见牌数，点击可展开明细）；后台连接状态在本页自动刷新。");
        help.setTextSize(15);
        help.setPadding(0, dp(14), 0, dp(14));
        root.addView(help);

        TextView serverLabel = new TextView(this);
        serverLabel.setText("分析服务地址");
        serverLabel.setTextSize(14);
        root.addView(serverLabel);

        server = new EditText(this);
        server.setSingleLine(true);
        server.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        server.setText(prefs().getString("server", "http://127.0.0.1:8013"));
        root.addView(server);

        backendStatus = new TextView(this);
        backendStatus.setTextSize(13);
        backendStatus.setPadding(0, dp(6), 0, dp(10));
        backendStatus.setText("后台：检测中…");
        root.addView(backendStatus);

        LinearLayout row = new LinearLayout(this);
        Button test = new Button(this);
        test.setText("测试连接");
        test.setOnClickListener(v -> testServer());
        row.addView(test, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));

        start = new Button(this);
        start.setText("开启悬浮窗");
        start.setOnClickListener(v -> beginCapture());
        row.addView(start, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        root.addView(row);

        CheckBox autoOpening = new CheckBox(this);
        autoOpening.setText("自动识别开局");
        autoOpening.setTextSize(14);
        autoOpening.setChecked(prefs().getBoolean("auto_opening", true));
        autoOpening.setOnCheckedChangeListener((view, checked) ->
                prefs().edit().putBoolean("auto_opening", checked).apply());
        root.addView(autoOpening);

        status = new TextView(this);
        status.setTextSize(14);
        status.setPadding(0, dp(10), 0, 0);
        root.addView(status);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(root);
        setContentView(scroll);
    }

    @Override protected void onResume() {
        super.onResume();
        handler.post(backendRefresh);
    }

    @Override protected void onPause() {
        handler.removeCallbacks(backendRefresh);
        super.onPause();
    }

    private void refreshBackend() {
        String overlay = CaptureService.isRunning() ? "悬浮窗运行中" : "悬浮窗未开启";
        String live = CaptureService.backend();
        if (live != null) {
            backendStatus.setText("后台：已连接 " + live + " · " + overlay);
            return;
        }
        if (!probing.compareAndSet(false, true)) return;
        new Thread(() -> {
            String found = CaptureService.isRunning() ? null : ServerFinder.find(prefs());
            probing.set(false);
            String text = found != null
                    ? "后台：已连接 " + found + " · " + overlay
                    : "后台：未连接（请确认电脑已启动 start-monitor.bat，USB 已插好）· " + overlay;
            runOnUiThread(() -> backendStatus.setText(text));
        }, "main-backend-probe").start();
    }

    private SharedPreferences prefs() {
        return getSharedPreferences("assistant", MODE_PRIVATE);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void beginCapture() {
        String address = server.getText().toString().trim();
        if (address.isEmpty()) address = "http://127.0.0.1:8013";
        if (!address.startsWith("http")) address = "http://" + address;
        prefs().edit().putString("server", address).apply();

        if (!Settings.canDrawOverlays(this)) {
            status.setText("请先允许“显示在其他应用上层”，返回后再点一次。");
            startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + getPackageName())));
            return;
        }
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQUEST_NOTIFICATIONS);
            return;
        }
        askScreenCapture();
    }

    private void askScreenCapture() {
        MediaProjectionManager manager = getSystemService(MediaProjectionManager.class);
        Intent intent = Build.VERSION.SDK_INT >= 34
                ? manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForUserChoice())
                : manager.createScreenCaptureIntent();
        startActivityForResult(intent, REQUEST_CAPTURE);
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == REQUEST_NOTIFICATIONS) {
            if (Settings.canDrawOverlays(this)) askScreenCapture();
            else startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + getPackageName())));
        }
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code != REQUEST_CAPTURE) return;
        if (result != RESULT_OK || data == null) {
            status.setText("未授权录屏，无法读取牌桌画面。");
            return;
        }
        Intent service = new Intent(this, CaptureService.class);
        service.putExtra("result", result).putExtra("data", data);
        startForegroundService(service);
        status.setText("悬浮窗已开启，正在返回游戏。");
        moveTaskToBack(true);
    }

    private void testServer() {
        String address = server.getText().toString().trim();
        if (!address.isEmpty()) prefs().edit().putString("server", ServerFinder.normalize(address)).apply();
        status.setText("正在自动寻找电脑后台…");
        new Thread(() -> {
            String found = ServerFinder.find(prefs());
            runOnUiThread(() -> {
                if (found == null) {
                    status.setText("未找到后台：请确认电脑已双击 guandan-nn\\start-monitor.bat，USB 线已连接；稍后会自动重试。");
                    return;
                }
                prefs().edit().putString("server", found).apply();
                server.setText(found);
                status.setText("连接成功");
                refreshBackend();
            });
        }, "server-test").start();
    }
}
