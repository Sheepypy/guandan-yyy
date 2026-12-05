package local.cardassist;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

public final class MainActivity extends Activity {
    private static final int REQUEST_CAPTURE = 42;
    private static final int REQUEST_NOTIFICATIONS = 43;
    private EditText server;
    private TextView status;
    private Button start;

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
        help.setText("悬浮窗读取牌桌画面，按“我方双上优先”的名次分值给出前 3 手推荐。\n\n"
                + "1. 电脑与手机 USB 相连，电脑运行 guandan-nn 的 start-mobile.bat；\n"
                + "2. 开启悬浮窗权限并允许录屏；\n"
                + "3. 返回游戏，点悬浮窗的“扫描/记牌/推荐”。\n\n"
                + "识别结果可手动校正。看不到其他三家剩牌时留空，程序会用公开记录推算。");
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

        status = new TextView(this);
        status.setTextSize(14);
        status.setPadding(0, dp(10), 0, 0);
        root.addView(status);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(root);
        setContentView(scroll);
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
        startActivityForResult(manager.createScreenCaptureIntent(), REQUEST_CAPTURE);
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
        if (!address.startsWith("http")) address = "http://" + address;
        String base = address.replaceAll("/+$", "");
        status.setText("正在连接 " + base + " …");
        new Thread(() -> {
            String message;
            try {
                HttpURLConnection link = (HttpURLConnection) new URL(base + "/api/mobile/health").openConnection();
                link.setConnectTimeout(5000);
                link.setReadTimeout(5000);
                link.setRequestProperty("Accept", "application/json");
                int code = link.getResponseCode();
                InputStream stream = code < 400 ? link.getInputStream() : link.getErrorStream();
                String body = new String(stream.readAllBytes(), "UTF-8");
                message = code < 400 ? "连接成功：" + body : "服务返回 " + code + "：" + body;
                link.disconnect();
            } catch (Exception error) {
                message = "连接失败：" + error.getMessage();
            }
            String finalMessage = message;
            runOnUiThread(() -> status.setText(finalMessage));
        }).start();
    }
}
