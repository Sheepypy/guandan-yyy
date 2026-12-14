package local.cardassist;

import android.Manifest;
import android.app.Activity;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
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
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import java.util.concurrent.atomic.AtomicBoolean;

public final class MainActivity extends Activity {
    private static final int REQUEST_CAPTURE = 42;
    private static final int REQUEST_NOTIFICATIONS = 43;
    private EditText server;
    private TextView status;
    private TextView backendStatus;
    /** Backend address / test button / status; only visible while the developer option is on. */
    private LinearLayout monitorBox;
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
        int pageColor = Color.rgb(243, 246, 241);
        int ink = Color.rgb(23, 49, 39);
        int muted = Color.rgb(71, 90, 82);
        int green = Color.rgb(29, 100, 73);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);

        LinearLayout hero = new LinearLayout(this);
        hero.setOrientation(LinearLayout.VERTICAL);
        hero.setPadding(dp(22), dp(21), dp(22), dp(22));
        hero.setBackground(surface(Color.rgb(21, 61, 47), 24));
        hero.addView(copy("牌桌助手", 29, Color.WHITE, true));
        addSpaced(hero, copy("在《大掼蛋》对局中查看余牌和四家出牌历史。", 15,
                Color.rgb(221, 239, 226), false), 6);

        Button start = new Button(this);
        start.setText("开始记牌");
        start.setTextSize(16);
        start.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        start.setTextColor(ink);
        start.setAllCaps(false);
        start.setStateListAnimator(null);
        start.setBackground(new RippleDrawable(ColorStateList.valueOf(0x27336B52),
                surface(Color.rgb(206, 241, 179), 14), null));
        start.setMinHeight(dp(52));
        start.setOnClickListener(v -> beginCapture());
        addSpaced(hero, start, 18);
        root.addView(hero);

        status = copy("", 14, green, false);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        addSpaced(root, status, 0);
        status.setVisibility(View.GONE);

        LinearLayout guide = new LinearLayout(this);
        guide.setOrientation(LinearLayout.VERTICAL);
        guide.setPadding(dp(18), dp(16), dp(18), dp(18));
        guide.setBackground(surface(Color.WHITE, 20));
        guide.addView(copy("使用方法", 20, ink, true));
        addGuideStep(guide, "1", "按提示授权",
                "允许「显示在其他应用上层」。采集屏幕时可选「单个应用」或「整个屏幕」。在微信小程序里玩时，可以选「整个屏幕」。", ink, muted, green);
        addGuideStep(guide, "2", "进入牌桌",
                "等悬浮窗显示「已记录 27 张」。没有自动开局时，点悬浮窗里的「开局」。", ink, muted, green);
        addGuideStep(guide, "3", "查看余牌和历史",
                "点悬浮窗上的余牌数字，展开各花色的余牌。点「历史」查看各家出牌和过牌。", ink, muted, green);
        addGuideStep(guide, "4", "操作悬浮窗",
                "「记牌」手动识别当前桌面，适合自动更新遗漏时使用。\n"
                        + "「暂停」暂时停止自动记牌，点「继续」恢复。\n"
                        + "「关闭」结束记牌并关闭悬浮窗。", ink, muted, green);
        addSpaced(root, guide, 16);

        Switch autoOpening = new Switch(this);
        autoOpening.setText("自动识别开局");
        autoOpening.setTextSize(15);
        autoOpening.setTextColor(ink);
        autoOpening.setPadding(dp(18), dp(12), dp(18), dp(12));
        autoOpening.setMinHeight(dp(52));
        autoOpening.setBackground(surface(Color.WHITE, 16));
        autoOpening.setChecked(prefs().getBoolean("auto_opening", true));
        autoOpening.setOnCheckedChangeListener((view, checked) ->
                prefs().edit().putBoolean("auto_opening", checked).apply());
        addSpaced(root, autoOpening, 12);

        LinearLayout developerSettings = new LinearLayout(this);
        developerSettings.setOrientation(LinearLayout.VERTICAL);
        developerSettings.setVisibility(View.GONE);
        Button developerToggle = new Button(this, null, android.R.attr.borderlessButtonStyle);
        developerToggle.setText("开发设置  ▾");
        developerToggle.setTextColor(muted);
        developerToggle.setAllCaps(false);
        developerToggle.setOnClickListener(v -> {
            boolean expand = developerSettings.getVisibility() != View.VISIBLE;
            developerSettings.setVisibility(expand ? View.VISIBLE : View.GONE);
            developerToggle.setText(expand ? "开发设置  ▴" : "开发设置  ▾");
        });
        addSpaced(root, developerToggle, 6);
        root.addView(developerSettings);

        // Developer option: upload screenshots to the PC capture monitor. Off = no network use.
        monitorBox = new LinearLayout(this);
        monitorBox.setOrientation(LinearLayout.VERTICAL);
        TextView serverLabel = new TextView(this);
        serverLabel.setText("分析服务地址");
        serverLabel.setTextSize(14);
        monitorBox.addView(serverLabel);

        server = new EditText(this);
        server.setSingleLine(true);
        server.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        server.setText(prefs().getString("server", "http://127.0.0.1:8013"));
        monitorBox.addView(server);

        backendStatus = new TextView(this);
        backendStatus.setTextSize(13);
        backendStatus.setPadding(0, dp(6), 0, dp(10));
        backendStatus.setText("后台：检测中…");
        monitorBox.addView(backendStatus);

        Button test = new Button(this);
        test.setText("测试连接");
        test.setOnClickListener(v -> testServer());
        monitorBox.addView(test);

        CheckBox monitor = new CheckBox(this);
        monitor.setText("连接电脑监控后台");
        monitor.setTextSize(14);
        boolean devOn = prefs().getBoolean("monitor", false);
        monitor.setChecked(devOn);
        monitor.setOnCheckedChangeListener((view, checked) -> {
            prefs().edit().putBoolean("monitor", checked).apply();
            monitorBox.setVisibility(checked ? View.VISIBLE : View.GONE);
            if (checked) refreshBackend();
        });
        CheckBox developerMode = new CheckBox(this);
        developerMode.setText("开发者模式");
        developerMode.setChecked(prefs().getBoolean("developer_mode", false));
        developerMode.setOnCheckedChangeListener((view, checked) ->
                prefs().edit().putBoolean("developer_mode", checked).apply());
        developerSettings.addView(developerMode);
        developerSettings.addView(monitor);
        monitorBox.setVisibility(devOn ? View.VISIBLE : View.GONE);
        developerSettings.addView(monitorBox);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(pageColor);
        scroll.setFillViewport(true);
        scroll.setClipToPadding(false);
        scroll.setOnApplyWindowInsetsListener((view, insets) -> {
            root.setPadding(dp(20) + insets.getSystemWindowInsetLeft(),
                    dp(18) + insets.getSystemWindowInsetTop(),
                    dp(20) + insets.getSystemWindowInsetRight(),
                    dp(16) + insets.getSystemWindowInsetBottom());
            return insets;
        });
        scroll.addView(root);
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(pageColor);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        setContentView(scroll);
        scroll.requestApplyInsets();
    }

    private GradientDrawable surface(int color, int radius) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(color);
        background.setCornerRadius(dp(radius));
        return background;
    }

    private TextView copy(String text, int size, int color, boolean bold) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(color);
        view.setLineSpacing(dp(2), 1);
        if (bold) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }

    private void addSpaced(LinearLayout parent, View view, int gap) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(gap);
        parent.addView(view, params);
    }

    private void addGuideStep(LinearLayout guide, String number, String title, String detail,
                              int ink, int muted, int green) {
        LinearLayout row = new LinearLayout(this);
        TextView index = copy(number, 13, green, true);
        index.setGravity(android.view.Gravity.CENTER);
        index.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        index.setBackground(surface(Color.rgb(232, 243, 228), 14));
        row.addView(index, new LinearLayout.LayoutParams(dp(27), dp(27)));
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(11), 0, 0, 0);
        content.addView(copy(title, 15, ink, true));
        addSpaced(content, copy(detail, 14, muted, false), 2);
        row.addView(content, new LinearLayout.LayoutParams(0, -2, 1));
        addSpaced(guide, row, 13);
    }

    private void showStatus(String message) {
        status.setText(message);
        status.setPadding(0, dp(10), 0, 0);
        status.setVisibility(View.VISIBLE);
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
        if (monitorBox.getVisibility() != View.VISIBLE) return; // developer option off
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
            showStatus("允许「显示在其他应用上层」，返回后再点「开始记牌」。");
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
            showStatus("未授权录屏，无法读取牌桌画面。");
            return;
        }
        Intent service = new Intent(this, CaptureService.class);
        service.putExtra("result", result).putExtra("data", data);
        startForegroundService(service);
        showStatus("悬浮窗已开启，正在返回游戏。");
        moveTaskToBack(true);
    }

    private void testServer() {
        if (!probing.compareAndSet(false, true)) {
            showStatus("正在检测电脑后台，请稍候。");
            return;
        }
        String address = server.getText().toString().trim();
        if (!address.isEmpty()) prefs().edit().putString("server", ServerFinder.normalize(address)).apply();
        showStatus("正在自动寻找电脑后台…");
        new Thread(() -> {
            String found = ServerFinder.find(prefs());
            runOnUiThread(() -> {
                probing.set(false);
                if (isDestroyed() || monitorBox.getVisibility() != View.VISIBLE) return;
                if (found == null) {
                    showStatus("未找到后台：请确认电脑已双击 game-server\\start-monitor.bat，USB 线已连接；稍后会自动重试。");
                    return;
                }
                prefs().edit().putString("server", found).apply();
                server.setText(found);
                showStatus("连接成功");
                refreshBackend();
            });
        }, "server-test").start();
    }
}
