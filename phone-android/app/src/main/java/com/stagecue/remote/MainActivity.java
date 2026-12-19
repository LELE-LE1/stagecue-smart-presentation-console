package com.stagecue.remote;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.Drawable;
import android.net.wifi.WifiManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ImageView;
import android.widget.FrameLayout;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Enumeration;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final int BG = Color.rgb(243, 246, 243);
    private static final int INK = Color.rgb(21, 48, 49);
    private static final int MUTED = Color.rgb(102, 123, 121);
    private static final int GREEN = Color.rgb(8, 127, 115);
    private static final int ORANGE = Color.rgb(201, 76, 42);
    private static final int BORDER = Color.rgb(218, 229, 224);
    private static final int CARD = Color.WHITE;
    private static final String DISCOVERY = "STAGECUE_DISCOVER";
    private static final int DISCOVERY_PORT = 8766;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private LinearLayout page;
    private EditText codeInput;
    private TextView connectionLine;
    private TextView slideCount;
    private TextView deckNameText;
    private TextView slideTitle;
    private TextView message;
    private String baseUrl = "";
    private String token = "";
    private boolean working;
    private boolean paired;
    private boolean laser;
    private boolean black;
    private boolean notes;
    private boolean whiteboardVisible;
    private String whiteboardText = "";
    private int slide = 12;
    private int total = 28;
    private String currentTitle = "TCP 三次握手";
    private long timerSeconds;
    private boolean timerRunning;
    private TextView timerDisplay;
    private Button timerAction;
    private Button laserAction;
    private Button notesAction;
    private Button blackAction;
    private TextView notePanel;
    private EditText whiteboardInput;
    private Button whiteboardSave;
    private ImageView slideImage;
    private FrameLayout slideFrame;
    private long lastLaserMove;
    private boolean laserMoveInFlight;
    private boolean laserMovePending;
    private boolean laserFlushScheduled;
    private float laserX = 50f;
    private float laserY = 50f;
    private float pendingLaserX = 50f;
    private float pendingLaserY = 50f;
    private View laserDot;
    private String imageRequestKey = "";
    private JSONObject lastState;
    private final Runnable poller = new Runnable() {
        @Override public void run() {
            if (paired && !working) io.execute(() -> fetchState(false));
            main.postDelayed(this, 1200);
        }
    };

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        android.content.SharedPreferences prefs = getSharedPreferences("stagecue", MODE_PRIVATE);
        baseUrl = prefs.getString("base", "");
        token = prefs.getString("token", "");
        buildPairPage("正在搜寻电脑控制台…");
        discover();
        if (!baseUrl.isEmpty() && !token.isEmpty()) {
            io.execute(() -> fetchState(true));
        }
        main.postDelayed(poller, 1200);
    }

    @Override protected void onDestroy() {
        super.onDestroy();
        main.removeCallbacks(poller);
        io.shutdownNow();
    }

    private int dp(float n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    private GradientDrawable shape(int color, int stroke, int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color); d.setCornerRadius(dp(radius));
        if (stroke != 0) d.setStroke(dp(1), stroke);
        return d;
    }

    private TextView text(String value, float size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(value); t.setTextSize(size); t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return t;
    }

    private LinearLayout column() {
        LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); return l;
    }

    private LinearLayout row() {
        LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.HORIZONTAL); l.setGravity(Gravity.CENTER_VERTICAL); return l;
    }

    private void add(LinearLayout parent, View child, int width, int height, int top) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(width < 0 ? width : dp(width), height < 0 ? height : dp(height));
        lp.topMargin = dp(top); parent.addView(child, lp);
    }

    private LinearLayout card() {
        LinearLayout c = column(); c.setPadding(dp(18), dp(16), dp(18), dp(16)); c.setBackground(shape(CARD, BORDER, 22)); return c;
    }

    private Button button(String label, int fill, int fg, Runnable action, int minHeight) {
        Button b = new Button(this); b.setText(label); b.setTextColor(fg); b.setTextSize(16); b.setAllCaps(false);
        b.setTypeface(Typeface.DEFAULT, Typeface.BOLD); b.setMinHeight(dp(minHeight)); b.setPadding(dp(14), dp(10), dp(14), dp(10));
        b.setBackground(shape(fill, fill == CARD ? BORDER : 0, 18)); b.setOnClickListener(v -> action.run());
        return b;
    }

    private ScrollView newPage() {
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true); scroll.setBackgroundColor(BG);
        page = column(); page.setPadding(dp(20), dp(16), dp(20), dp(24)); scroll.addView(page); setContentView(scroll); return scroll;
    }

    private void buildPairPage(String status) {
        paired = false;
        newPage();
        add(page, text("StageCue", 15, GREEN, true), -1, -2, 12);
        add(page, text("演讲遥控器", 30, INK, true), -1, -2, 16);
        add(page, text("手机和电脑连接同一 Wi‑Fi，输入电脑端显示的配对码。", 15, MUTED, false), -1, -2, 8);

        LinearLayout statusCard = card();
        LinearLayout statusRow = row();
        View dot = new View(this); dot.setBackground(shape(GREEN, 0, 10));
        statusRow.addView(dot, new LinearLayout.LayoutParams(dp(12), dp(12)));
        connectionLine = text(status, 15, INK, true); LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(0, -2, 1); cp.leftMargin = dp(10); statusRow.addView(connectionLine, cp);
        statusCard.addView(statusRow);
        add(page, statusCard, -1, -2, 26);

        LinearLayout pairCard = card();
        pairCard.addView(text("输入配对码", 18, INK, true));
        pairCard.addView(text("配对码显示在电脑端 StageCue 控制台。", 14, MUTED, false), new LinearLayout.LayoutParams(-1, -2));
        codeInput = new EditText(this); codeInput.setSingleLine(true); codeInput.setInputType(2); codeInput.setTextSize(27); codeInput.setLetterSpacing(.28f); codeInput.setGravity(Gravity.CENTER);
        codeInput.setHint("000000"); codeInput.setHintTextColor(Color.rgb(169, 183, 177)); codeInput.setTextColor(INK); codeInput.setBackground(shape(BG, BORDER, 16));
        LinearLayout.LayoutParams ip = new LinearLayout.LayoutParams(-1, dp(64)); ip.topMargin = dp(16); pairCard.addView(codeInput, ip);
        Button connect = button("自动查找并连接", ORANGE, Color.WHITE, () -> beginPair(), 58);
        add(pairCard, connect, -1, -2, 14);
        message = text("输入 6 位码后，应用会在局域网自动寻找电脑。", 13, MUTED, false);
        add(pairCard, message, -1, -2, 10);
        add(page, pairCard, -1, -2, 18);

        LinearLayout help = card(); help.setBackground(shape(Color.rgb(232, 240, 235), 0, 20));
        help.addView(text("连接方式", 15, INK, true));
        add(help, text("01  电脑打开 StageCue\n02  手机输入 6 位配对码\n03  自动发现并连接，无需输入网址", 14, MUTED, false), -1, -2, 8);
        add(page, help, -1, -2, 16);

        codeInput.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) { if (s.length() == 6 && !paired) beginPair(); }
            @Override public void afterTextChanged(Editable e) { }
        });
    }

    private void discover() {
        if (working) return;
        io.execute(() -> {
            String found = scanNetwork();
            main.post(() -> {
                if (!paired && connectionLine != null) connectionLine.setText(found == null ? "未找到电脑，请确认同一 Wi‑Fi" : "已找到电脑 · 输入配对码连接");
            });
            if (found != null) baseUrl = found;
        });
    }

    private String scanNetwork() {
        byte[] payload = DISCOVERY.getBytes(StandardCharsets.UTF_8);
        List<InetAddress> broadcasts = new ArrayList<>();
        try {
            Enumeration<NetworkInterface> interfaces = NetworkInterface.getNetworkInterfaces();
            while (interfaces != null && interfaces.hasMoreElements()) {
                NetworkInterface ni = interfaces.nextElement();
                if (!ni.isUp()) continue;
                for (java.net.InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    InetAddress bcast = ia.getBroadcast();
                    if (bcast != null && !broadcasts.contains(bcast)) broadcasts.add(bcast);
                }
            }
        } catch (Exception ignored) { }
        try { broadcasts.add(InetAddress.getByName("255.255.255.255")); } catch (Exception ignored) { }
        for (int attempt = 0; attempt < 3; attempt++) {
            try (DatagramSocket socket = new DatagramSocket()) {
                socket.setBroadcast(true); socket.setSoTimeout(800);
                for (InetAddress destination : broadcasts) {
                    try { socket.send(new DatagramPacket(payload, payload.length, destination, DISCOVERY_PORT)); } catch (Exception ignored) { }
                }
                long until = System.currentTimeMillis() + 900;
                while (System.currentTimeMillis() < until) {
                    try {
                        byte[] buf = new byte[512]; DatagramPacket response = new DatagramPacket(buf, buf.length);
                        socket.receive(response);
                        JSONObject data = new JSONObject(new String(response.getData(), response.getOffset(), response.getLength(), StandardCharsets.UTF_8));
                        if ("stagecue".equals(data.optString("service"))) return "http://" + response.getAddress().getHostAddress() + ":" + data.optInt("port", 8765);
                    } catch (java.net.SocketTimeoutException timeout) { break; }
                    catch (Exception ignored) { }
                }
            } catch (Exception ignored) { }
        }
        return null;
    }

    private void beginPair() {
        if (working || paired || codeInput == null) return;
        String code = codeInput.getText().toString().trim();
        if (!code.matches("\\d{6}")) { message.setText("请输入电脑端显示的 6 位数字配对码。"); return; }
        working = true; message.setText("正在自动查找并连接…");
        io.execute(() -> {
            String discovered = scanNetwork();
            String candidate = discovered != null ? discovered : baseUrl;
            try {
                if (candidate == null || candidate.isEmpty()) throw new Exception("未发现电脑。确认电脑端服务已启动，并检查防火墙的 TCP 8765、UDP 8766 规则。");
                JSONObject result = request(candidate + "/api/pair", "POST", null, new JSONObject().put("code", code));
                String newToken = result.getString("token");
                baseUrl = candidate; token = newToken;
                getSharedPreferences("stagecue", MODE_PRIVATE).edit().putString("base", baseUrl).putString("token", token).apply();
                main.post(() -> { working = false; paired = true; applyState(result.optJSONObject("state")); buildRemotePage(); });
            } catch (Exception error) {
                String detail = error.getMessage() == null ? "连接失败，请重试。" : error.getMessage();
                main.post(() -> { working = false; if (message != null) message.setText(detail); if (connectionLine != null) connectionLine.setText("连接失败"); });
            }
        });
    }

    private JSONObject request(String url, String method, String auth, JSONObject body) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(url).openConnection();
        conn.setConnectTimeout(4000); conn.setReadTimeout(4000); conn.setRequestMethod(method);
        if (auth != null) conn.setRequestProperty("X-StageCue-Token", auth);
        if (body != null) {
            conn.setDoOutput(true); conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            try (OutputStream out = conn.getOutputStream()) { out.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
        }
        int status = conn.getResponseCode();
        java.io.InputStream stream = status < 400 ? conn.getInputStream() : conn.getErrorStream();
        StringBuilder content = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            String line; while ((line = reader.readLine()) != null) content.append(line);
        }
        conn.disconnect();
        JSONObject result = new JSONObject(content.toString());
        if (status >= 400) throw new Exception(result.optString("error", "请求失败：" + status));
        return result;
    }

    private void applyState(JSONObject state) {
        if (state == null) return;
        lastState = state;
        slide = state.optInt("slide", slide); total = state.optInt("total", total);
        currentTitle = state.optString("title", currentTitle); laser = state.optBoolean("laser", laser);
        laserX = (float) state.optDouble("laserX", laserX); laserY = (float) state.optDouble("laserY", laserY);
        if (deckNameText != null) deckNameText.setText(state.optString("deckName", "尚未选择演示文稿"));
        black = state.optBoolean("black", black); notes = state.optBoolean("notesVisible", notes);
        whiteboardVisible = state.optBoolean("whiteboardVisible", notes);
        whiteboardText = state.optString("whiteboardText", whiteboardText);
        if (whiteboardInput != null && !whiteboardInput.hasFocus() && !whiteboardText.equals(whiteboardInput.getText().toString())) whiteboardInput.setText(whiteboardText);
        timerRunning = state.optBoolean("timerRunning", timerRunning); timerSeconds = state.optLong("timerSeconds", timerSeconds);
        if (slideCount != null) slideCount.setText(String.format(java.util.Locale.getDefault(), "%02d / %02d", slide, total));
        if (slideTitle != null) slideTitle.setText(currentTitle);
        renderTimer();
        if (laserAction != null) laserAction.setText(laser ? "关闭激光笔" : "激光笔");
        if (notesAction != null) notesAction.setText(whiteboardVisible ? "隐藏白板" : "白板");
        if (blackAction != null) blackAction.setText(black ? "恢复画面" : "黑屏");
        if (slideImage != null) slideImage.setVisibility(black ? View.INVISIBLE : View.VISIBLE);
        if (laserDot != null) {
            laserDot.setVisibility(laser && !black && state.optBoolean("hasDeck", false) ? View.VISIBLE : View.GONE);
            positionLaserDot(laserX, laserY);
        }
        if (notePanel != null) notePanel.setVisibility(whiteboardVisible ? View.VISIBLE : View.GONE);
        if (whiteboardInput != null) whiteboardInput.setVisibility(whiteboardVisible ? View.VISIBLE : View.GONE);
        if (whiteboardSave != null) whiteboardSave.setVisibility(whiteboardVisible ? View.VISIBLE : View.GONE);
        refreshSlideImage(state);
    }

    private void refreshSlideImage(JSONObject state) {
        if (slideImage == null) return;
        boolean hasDeck = state != null && state.optBoolean("hasDeck", false);
        if (!hasDeck) {
            imageRequestKey = "";
            slideImage.setImageDrawable(null);
            slideImage.setVisibility(View.GONE);
            return;
        }
        String deckId = state.optString("deckId", "");
        int currentSlide = state.optInt("slide", 0);
        String key = deckId + ":" + currentSlide;
        if (key.equals(imageRequestKey)) return;
        imageRequestKey = key;
        slideImage.setVisibility(state.optBoolean("black", false) ? View.INVISIBLE : View.VISIBLE);
        io.execute(() -> {
            try {
                String query = "?token=" + java.net.URLEncoder.encode(token, "UTF-8")
                        + "&deck=" + java.net.URLEncoder.encode(deckId, "UTF-8")
                        + "&slide=" + currentSlide;
                HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl + "/api/slide-image" + query).openConnection();
                conn.setConnectTimeout(4000); conn.setReadTimeout(8000);
                if (conn.getResponseCode() >= 400) throw new Exception("幻灯片图片加载失败");
                Bitmap bitmap;
                try (java.io.InputStream input = conn.getInputStream()) { bitmap = BitmapFactory.decodeStream(input); }
                conn.disconnect();
                main.post(() -> {
                    if (slideImage != null && bitmap != null) {
                        slideImage.setImageBitmap(bitmap);
                        positionLaserDot(laserX, laserY);
                    }
                });
            } catch (Exception ignored) { }
        });
    }

    private void fetchState(boolean initial) {
        try {
            JSONObject result = request(baseUrl + "/api/state", "GET", token, null);
            JSONObject state = result.optJSONObject("state");
            main.post(() -> { applyState(state); if (initial && !paired) { paired = true; buildRemotePage(); } });
        } catch (Exception error) {
            if (initial) {
                getSharedPreferences("stagecue", MODE_PRIVATE).edit().remove("token").apply(); token = "";
                main.post(() -> buildPairPage("电脑已找到，请重新输入配对码"));
            }
        }
    }

    private void control(String action) { control(action, null); }

    private void control(String action, Object value) {
        if (!paired || working) return;
        working = true;
        io.execute(() -> {
            try {
                JSONObject body = new JSONObject().put("token", token).put("action", action);
                if (value != null) body.put("value", value);
                JSONObject result = request(baseUrl + "/api/control", "POST", null, body);
                JSONObject state = result.optJSONObject("state");
                main.post(() -> {
                    working = false;
                    if (connectionLine != null) {
                        connectionLine.setText("已连接到演示电脑");
                        connectionLine.setTextColor(INK);
                    }
                    applyState(state);
                });
            } catch (Exception error) {
                String detail = error.getMessage() == null ? "控制失败，请确认电脑端服务正常。" : error.getMessage();
                main.post(() -> {
                    working = false;
                    if (connectionLine != null) {
                        connectionLine.setText("控制失败 · " + detail);
                        connectionLine.setTextColor(Color.rgb(180, 62, 45));
                    }
                });
            }
        });
    }

    private void buildRemotePage() {
        paired = true; newPage();
        LinearLayout top = row();
        LinearLayout titles = column(); titles.addView(text("StageCue", 14, GREEN, true)); titles.addView(text("演讲遥控器", 27, INK, true));
        top.addView(titles, new LinearLayout.LayoutParams(0, -2, 1));
        Button disconnect = button("断开", BG, MUTED, () -> confirmDisconnect(), 44); top.addView(disconnect);
        add(page, top, -1, -2, 8);
        LinearLayout connected = card(); connected.setOrientation(LinearLayout.HORIZONTAL);
        View dot = new View(this); dot.setBackground(shape(GREEN, 0, 12)); connected.addView(dot, new LinearLayout.LayoutParams(dp(12), dp(12)));
        connectionLine = text("已连接到演示电脑", 14, INK, true); LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(0, -2, 1); clp.leftMargin = dp(10); connected.addView(connectionLine, clp);
        add(page, connected, -1, -2, 18);

        LinearLayout deck = row(); LinearLayout deckNames = column(); deckNames.addView(text("当前演示", 13, MUTED, false)); deckNameText = text(lastState == null ? "尚未选择演示文稿" : lastState.optString("deckName", "尚未选择演示文稿"), 18, INK, true); deckNames.addView(deckNameText);
        deck.addView(deckNames, new LinearLayout.LayoutParams(0, -2, 1)); slideCount = text(String.format(java.util.Locale.getDefault(), "%02d / %02d", slide, total), 19, INK, true); deck.addView(slideCount);
        add(page, deck, -1, -2, 20);

        LinearLayout preview = column(); preview.setPadding(dp(12), dp(12), dp(12), dp(12)); preview.setBackground(shape(INK, 0, 22));
        slideFrame = new FrameLayout(this); FrameLayout imageFrame = slideFrame; imageFrame.setBackgroundColor(Color.rgb(25, 43, 49));
        slideImage = new ImageView(this); slideImage.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        imageFrame.addView(slideImage, new FrameLayout.LayoutParams(-1, -1));
        laserDot = new View(this); laserDot.setBackground(shape(Color.rgb(255, 70, 63), Color.WHITE, 18));
        FrameLayout.LayoutParams laserParams = new FrameLayout.LayoutParams(dp(18), dp(18), Gravity.CENTER);
        imageFrame.addView(laserDot, laserParams);
        imageFrame.setOnTouchListener((view, event) -> {
            if (!laser || lastState == null || !lastState.optBoolean("hasDeck", false)) return true;
            int action = event.getActionMasked();
            if (action == android.view.MotionEvent.ACTION_DOWN || action == android.view.MotionEvent.ACTION_MOVE) {
                float[] content = slideContentRect();
                float x = Math.max(0f, Math.min(100f, (event.getX() - content[0]) / Math.max(1f, content[2]) * 100f));
                float y = Math.max(0f, Math.min(100f, (event.getY() - content[1]) / Math.max(1f, content[3]) * 100f));
                laserX = x;
                laserY = y;
                positionLaserDot(x, y);
                queueLaserMove(x, y);
                return true;
            }
            return true;
        });
        add(preview, imageFrame, -1, dp(190), 0);
        slideTitle = text(currentTitle, 18, Color.WHITE, true); add(preview, slideTitle, -1, -2, 12);
        add(page, preview, -1, -2, 14);

        LinearLayout controls = row(); Button prev = button("‹  上一页", CARD, INK, () -> control("previous"), 74);
        Button next = button("下一页  ›", ORANGE, Color.WHITE, () -> control("next"), 74);
        LinearLayout.LayoutParams half = new LinearLayout.LayoutParams(0, dp(74), 1); controls.addView(prev, half);
        LinearLayout.LayoutParams half2 = new LinearLayout.LayoutParams(0, dp(74), 1); half2.leftMargin = dp(10); controls.addView(next, half2);
        add(page, controls, -1, -2, 14);

        add(page, text("演讲工具", 15, INK, true), -1, -2, 22);
        LinearLayout tools1 = row(); addTool(tools1, "激光笔", "laser", 0); addTool(tools1, "白板", "whiteboard_toggle", dp(8));
        add(page, tools1, -1, -2, 10);
        LinearLayout tools2 = row(); addTool(tools2, "黑屏", "black", 0); addTool(tools2, "跳转页", "goto", dp(8));
        add(page, tools2, -1, -2, 8);
        notePanel = text("白板内容会保存到电脑端，可用于布置作业。", 12, MUTED, false);
        notePanel.setPadding(dp(14), dp(10), dp(14), dp(2));
        add(page, notePanel, -1, -2, 10);
        whiteboardInput = new EditText(this); whiteboardInput.setHint("输入要布置的作业或提醒…"); whiteboardInput.setText(whiteboardText); whiteboardInput.setGravity(Gravity.TOP); whiteboardInput.setMinLines(4); whiteboardInput.setPadding(dp(14), dp(10), dp(14), dp(10)); whiteboardInput.setBackground(shape(Color.WHITE, 0, 14));
        add(page, whiteboardInput, -1, -2, 6);
        whiteboardSave = button("保存白板", BG, GREEN, () -> control("whiteboard_set", whiteboardInput.getText().toString()), 44);
        add(page, whiteboardSave, -1, -2, 8);
        LinearLayout timer = card(); timer.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout timerCopy = column(); timerCopy.addView(text("演讲计时", 13, MUTED, false));
        timerDisplay = text("00:00", 24, INK, true); timerCopy.addView(timerDisplay);
        timer.addView(timerCopy, new LinearLayout.LayoutParams(0, -2, 1));
        timerAction = button(timerRunning ? "暂停" : "开始", BG, GREEN, () -> control("timer_toggle"), 48); timer.addView(timerAction);
        add(page, timer, -1, -2, 16);
        Button resetTimer = button("计时归零", BG, MUTED, () -> control("timer_reset"), 44);
        add(page, resetTimer, -1, -2, 8);
        add(page, text("局域网加密外的普通 HTTP 原型，仅在可信本地网络使用。", 12, MUTED, false), -1, -2, 14);
        renderTimer();
        if (lastState != null) refreshSlideImage(lastState);
        if (laserAction != null) laserAction.setText(laser ? "关闭激光笔" : "激光笔");
        if (notesAction != null) notesAction.setText(whiteboardVisible ? "隐藏白板" : "白板");
        if (blackAction != null) blackAction.setText(black ? "恢复画面" : "黑屏");
        if (laserDot != null) {
            laserDot.setVisibility(laser && !black && lastState != null && lastState.optBoolean("hasDeck", false) ? View.VISIBLE : View.GONE);
            positionLaserDot(laserX, laserY);
        }
        if (notePanel != null) notePanel.setVisibility(whiteboardVisible ? View.VISIBLE : View.GONE);
        if (whiteboardInput != null) whiteboardInput.setVisibility(whiteboardVisible ? View.VISIBLE : View.GONE);
        if (whiteboardSave != null) whiteboardSave.setVisibility(whiteboardVisible ? View.VISIBLE : View.GONE);
    }

    private void addTool(LinearLayout row, String label, String action, int margin) {
        Button b = button(label, CARD, INK, () -> {
            if ("goto".equals(action)) showGoto(); else control(action);
        }, 58);
        if ("laser".equals(action)) laserAction = b;
        if ("whiteboard_toggle".equals(action)) notesAction = b;
        if ("black".equals(action)) blackAction = b;
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, dp(58), 1); p.leftMargin = margin; row.addView(b, p);
    }

    private float[] slideContentRect() {
        float frameWidth = slideFrame == null ? 0f : slideFrame.getWidth();
        float frameHeight = slideFrame == null ? 0f : slideFrame.getHeight();
        if (frameWidth <= 0f || frameHeight <= 0f) return new float[]{0f, 0f, frameWidth, frameHeight};
        Drawable drawable = slideImage == null ? null : slideImage.getDrawable();
        int imageWidth = drawable == null ? 0 : drawable.getIntrinsicWidth();
        int imageHeight = drawable == null ? 0 : drawable.getIntrinsicHeight();
        if (imageWidth <= 0 || imageHeight <= 0) return new float[]{0f, 0f, frameWidth, frameHeight};
        float scale = Math.min(frameWidth / imageWidth, frameHeight / imageHeight);
        float contentWidth = imageWidth * scale;
        float contentHeight = imageHeight * scale;
        return new float[]{(frameWidth - contentWidth) / 2f, (frameHeight - contentHeight) / 2f, contentWidth, contentHeight};
    }

    private void positionLaserDot(float x, float y) {
        if (laserDot == null || slideFrame == null || slideFrame.getWidth() <= 0 || slideFrame.getHeight() <= 0) return;
        float[] content = slideContentRect();
        int dotWidth = laserDot.getWidth() > 0 ? laserDot.getWidth() : dp(18);
        int dotHeight = laserDot.getHeight() > 0 ? laserDot.getHeight() : dp(18);
        int left = Math.round(content[0] + content[2] * x / 100f - dotWidth / 2f);
        int top = Math.round(content[1] + content[3] * y / 100f - dotHeight / 2f);
        int minLeft = Math.round(content[0]);
        int minTop = Math.round(content[1]);
        int maxLeft = Math.round(content[0] + content[2] - dotWidth);
        int maxTop = Math.round(content[1] + content[3] - dotHeight);
        left = Math.max(minLeft, Math.min(maxLeft, left));
        top = Math.max(minTop, Math.min(maxTop, top));
        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams) laserDot.getLayoutParams();
        params.gravity = Gravity.TOP | Gravity.LEFT;
        params.width = dotWidth;
        params.height = dotHeight;
        params.leftMargin = left;
        params.topMargin = top;
        laserDot.setLayoutParams(params);
    }

    private void queueLaserMove(float x, float y) {
        pendingLaserX = x;
        pendingLaserY = y;
        laserMovePending = true;
        if (laserMoveInFlight || laserFlushScheduled) return;
        long wait = Math.max(0L, 45L - (System.currentTimeMillis() - lastLaserMove));
        laserFlushScheduled = true;
        main.postDelayed(() -> {
            laserFlushScheduled = false;
            flushLaserMove();
        }, wait);
    }

    private void flushLaserMove() {
        if (laserMoveInFlight || !laserMovePending || !paired || !laser) return;
        laserMovePending = false;
        laserMoveInFlight = true;
        lastLaserMove = System.currentTimeMillis();
        final float x = pendingLaserX;
        final float y = pendingLaserY;
        io.execute(() -> {
            try {
                JSONObject body = new JSONObject().put("token", token).put("action", "laser_move")
                        .put("value", new JSONObject().put("x", x).put("y", y));
                JSONObject result = request(baseUrl + "/api/control", "POST", null, body);
                JSONObject state = result.optJSONObject("state");
                main.post(() -> {
                    laserMoveInFlight = false;
                    applyState(state);
                    if (laserMovePending) queueLaserMove(pendingLaserX, pendingLaserY);
                });
            } catch (Exception ignored) {
                main.post(() -> {
                    laserMoveInFlight = false;
                    if (laserMovePending) queueLaserMove(pendingLaserX, pendingLaserY);
                });
            }
        });
    }

    private void showGoto() {
        EditText input = new EditText(this); input.setInputType(2); input.setHint("页码"); input.setPadding(dp(14), 0, dp(14), 0);
        new AlertDialog.Builder(this).setTitle("跳转到页面").setView(input)
                .setNegativeButton("取消", null).setPositiveButton("跳转", (dialog, which) -> {
                    try { int target = Integer.parseInt(input.getText().toString()); gotoSlide(target); } catch (Exception ignored) { }
                }).show();
    }

    private void gotoSlide(int target) {
        if (!paired || working) return;
        working = true;
        io.execute(() -> {
            try {
                JSONObject result = request(baseUrl + "/api/control", "POST", null,
                        new JSONObject().put("token", token).put("action", "goto").put("value", target));
                main.post(() -> { working = false; applyState(result.optJSONObject("state")); });
            } catch (Exception e) { main.post(() -> working = false); }
        });
    }

    private void renderTimer() {
        if (timerDisplay != null) timerDisplay.setText(String.format(java.util.Locale.getDefault(), "%02d:%02d", timerSeconds / 60, timerSeconds % 60));
        if (timerAction != null) timerAction.setText(timerRunning ? "暂停" : "开始");
    }

    private void confirmDisconnect() {
        new AlertDialog.Builder(this).setTitle("断开手机连接？").setMessage("你可以随时重新输入配对码连接。").setNegativeButton("取消", null)
                .setPositiveButton("断开", (d, w) -> {
                    getSharedPreferences("stagecue", MODE_PRIVATE).edit().remove("token").apply(); token = ""; paired = false; buildPairPage("已断开，请输入配对码重新连接"); discover();
                }).show();
    }
}

