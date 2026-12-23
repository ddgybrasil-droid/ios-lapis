package dev.lapis.display;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.hardware.display.DisplayManager;
import android.net.Uri;
import android.provider.Settings;
import android.view.Display;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.IOException;

public final class Selector extends Activity {
    static final String KEY = "peak_refresh_rate";
    private LinearLayout panel;
    private final Peak.Setting setting = new Peak.Setting() {
        public boolean allowed() { return Settings.System.canWrite(Selector.this); }
        public String read() { return Settings.System.getString(getContentResolver(), KEY); }
        public boolean write(String value) {
            return Settings.System.putString(getContentResolver(), KEY, value);
        }
    };

    @Override protected void onResume() {
        super.onResume();
        render("");
    }

    private Peak available() {
        Peak peak = new Peak(getNoBackupFilesDir().toPath().resolve("peak.saved"));
        Display screen = getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
        if (screen != null) {
            Display.Mode current = screen.getMode();
            for (Display.Mode mode : screen.getSupportedModes()) {
                if (mode.getPhysicalWidth() == current.getPhysicalWidth()
                        && mode.getPhysicalHeight() == current.getPhysicalHeight()) {
                    peak.add(mode.getRefreshRate());
                }
            }
        }
        return peak;
    }

    private void render(String message) {
        ScrollView scroll = new ScrollView(this);
        scroll.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });
        panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        int gap = Math.round(20 * getResources().getDisplayMetrics().density);
        panel.setPadding(gap, gap, gap, gap);
        scroll.addView(panel);
        setContentView(scroll);
        text("Пиковая частота", 28);
        if (!message.isEmpty()) text(message, 18);
        text("Лимит для основного экрана. Android может снизить частоту в зависимости "
                + "от приложения, температуры и заряда.", 16);
        Peak peak = available();
        boolean allowed = setting.allowed();
        try {
            String raw = setting.read();
            text("Значение в системе: " + (raw == null ? "не задано" : raw + " Гц"), 18);
        } catch (SecurityException e) {
            text("Прошивка закрыла доступ к настройке.", 16);
            return;
        }
        if (!allowed) {
            text("Чтобы изменить лимит, разрешите Lapis менять системные настройки. "
                    + "Затем вернитесь и выберите частоту.", 16);
            button("Открыть настройки доступа", true, v -> {
                try {
                    startActivity(new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS,
                            Uri.parse("package:" + getPackageName())));
                } catch (ActivityNotFoundException | SecurityException e) {
                    render("Откройте вручную: Настройки → Приложения → Специальный доступ "
                            + "→ Изменение системных настроек.");
                }
            });
        }
        if (peak.modes.isEmpty()) text("Для этого разрешения нет подходящих режимов.", 16);
        for (int label : peak.modes.keySet()) {
            button(label + " Гц", allowed, v -> change(label));
        }
        button("Вернуть исходное значение", allowed && peak.saved(), v -> change(0));
        text("Перед удалением Lapis верните исходное значение. Для быстрого доступа "
                + "добавьте плитку «Частота экрана» при редактировании шторки.", 15);
    }

    private void change(int label) {
        try {
            Peak peak = available();
            boolean ok = label == 0 ? peak.restore(setting) : peak.apply(setting, label);
            if (ok) {
                render(label == 0 ? "Исходное значение восстановлено." : "Лимит записан.");
                return;
            }
        } catch (IOException | SecurityException | IllegalArgumentException e) {
            // Keep the original snapshot available after any rejected or partial write.
        }
        render("Не удалось подтвердить изменение. Проверьте доступ, режимы экрана "
                + "и ограничения прошивки.");
    }

    private void text(String value, int size) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setPadding(0, 12, 0, 24);
        panel.addView(view);
    }

    private void button(String title, boolean enabled, View.OnClickListener click) {
        Button button = new Button(this);
        button.setText(title);
        button.setAllCaps(false);
        button.setEnabled(enabled);
        button.setOnClickListener(click);
        panel.addView(button);
    }
}
