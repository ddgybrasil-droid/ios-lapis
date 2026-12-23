package dev.lapis.visual;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.res.AssetManager;
import android.graphics.Insets;
import android.opengl.GLSurfaceView;
import android.os.Bundle;
import android.view.Display;
import android.view.Gravity;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.util.*;
import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;
import static android.opengl.GLES30.*;

public final class Lab extends Activity implements GLSurfaceView.Renderer {
    private GLSurfaceView surface;
    private TextView stats;
    private Button autoTest, results;
    private final List<android.view.View> manual = new ArrayList<>();
    private Benchmark active; // UI thread
    private Benchmark run;    // GL thread
    // All rendering state, including control changes, belongs to the GL thread.
    private int scale = 65, mode = 2;
    private int width, height, inputW, inputH, scene, scalePass, texture, fbo;
    private long start, last, window;
    private final long[] intervals = new long[1024];
    private int samples;
    private boolean failed;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(0xff101323);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            Insets p = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            view.setPadding(p.left, p.top, p.right, p.bottom);
            return insets;
        });
        stats = new TextView(this);
        stats.setTextColor(0xffa7efff);
        stats.setGravity(Gravity.CENTER);
        stats.setTextSize(16);
        stats.setLines(2);
        stats.setText("LAPIS  /  Запуск тестовой сцены…");
        root.addView(stats);
        surface = new GLSurfaceView(this);
        surface.setEGLContextClientVersion(3);
        surface.setRenderer(this);
        root.addView(surface, new LinearLayout.LayoutParams(-1, 0, 1));
        root.addView(controls(new String[]{"Линейный", "Lapis", "Сравнить"}, 2, false));
        root.addView(controls(new String[]{"50%", "65%", "78%", "100%"}, 1, true));
        Display display = getDisplay();
        Display.Mode current = display.getMode();
        float peak = current.getRefreshRate();
        for (Display.Mode option : getDisplay().getSupportedModes()) {
            if (option.getPhysicalWidth() == current.getPhysicalWidth()
                    && option.getPhysicalHeight() == current.getPhysicalHeight()) {
                peak = Math.max(peak, option.getRefreshRate());
            }
        }
        final float requested = peak;
        CheckBox highRate = new CheckBox(this);
        highRate.setText("Макс. " + Math.round(peak) + " Гц");
        highRate.setOnCheckedChangeListener((button, enabled) -> {
            WindowManager.LayoutParams params = getWindow().getAttributes();
            params.preferredRefreshRate = enabled ? requested : 0;
            getWindow().setAttributes(params);
            surface.queueEvent(() -> last = 0);
        });
        manual.add(highRate);
        LinearLayout actions = new LinearLayout(this);
        actions.setGravity(Gravity.CENTER);
        actions.addView(highRate, new LinearLayout.LayoutParams(0, -2, 1));
        autoTest = new Button(this);
        autoTest.setOnClickListener(v -> {
            if (active != null) {
                cancelRun();
                return;
            }
            Benchmark next = new Benchmark(display::getRefreshRate);
            active = next;
            setRunning(true);
            surface.queueEvent(() -> {
                run = next;
                last = 0;
            });
        });
        actions.addView(autoTest);
        results = new Button(this);
        results.setText("Отчёт");
        results.setOnClickListener(v -> showReport());
        actions.addView(results);
        root.addView(actions);
        setRunning(false);
        setContentView(root);
    }

    private void setRunning(boolean running) {
        for (android.view.View v : manual) v.setEnabled(!running);
        autoTest.setText(running ? "Стоп" : "Автотест");
        results.setEnabled(!running);
        surface.setKeepScreenOn(running);
    }

    private void cancelRun() {
        if (active == null) return;
        active = null;
        setRunning(false);
        surface.queueEvent(() -> {
            run = null;
            last = 0;
        });
    }

    private void showReport() {
        String text = getPreferences(MODE_PRIVATE).getString("lastRun", "");
        if (text.isEmpty()) {
            Toast.makeText(this, "Нет отчёта. Запусти «Автотест» и дождись конца 8-го этапа.",
                    Toast.LENGTH_LONG).show();
            return;
        }
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Результаты автотеста")
                .setMessage(text)
                .setNegativeButton("Закрыть", null)
                .setNeutralButton("Поделиться", null)
                .setPositiveButton("Копировать", null)
                .show();
        TextView message = dialog.findViewById(android.R.id.message);
        if (message != null) message.setTextIsSelectable(true);
        // Keep the report open when the user cancels sharing or the ROM lacks a chooser.
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            try {
                getSystemService(ClipboardManager.class).setPrimaryClip(
                        ClipData.newPlainText("Lapis Visual Lab", text));
                dialog.setTitle("Отчёт скопирован");
            } catch (SecurityException e) {
                Toast.makeText(this, "Зажми текст отчёта и выбери «Выделить всё» → «Копировать».",
                        Toast.LENGTH_LONG).show();
            }
        });
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
            Intent share = new Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_TEXT, text);
            try {
                startActivity(Intent.createChooser(share, "Отправить результат"));
            } catch (ActivityNotFoundException | SecurityException e) {
                Toast.makeText(this, "Отправка недоступна. Нажми «Копировать».",
                        Toast.LENGTH_LONG).show();
            }
        });
    }

    private RadioGroup controls(String[] names, int selected, boolean resolution) {
        RadioGroup group = new RadioGroup(this);
        group.setOrientation(RadioGroup.HORIZONTAL);
        for (String name : names) {
            RadioButton choice = new RadioButton(this);
            choice.setId(android.view.View.generateViewId());
            choice.setText(name);
            choice.setGravity(Gravity.CENTER);
            choice.setTextColor(0xffeef4ff);
            manual.add(choice);
            group.addView(choice, new RadioGroup.LayoutParams(0, -2, 1));
        }
        group.check(group.getChildAt(selected).getId());
        group.setOnCheckedChangeListener((g, id) -> {
            int index = g.indexOfChild(g.findViewById(id));
            if (index < 0) return;
            surface.queueEvent(() -> {
                if (resolution) scale = Benchmark.SCALES[index];
                else mode = index;
                last = 0;
            });
        });
        return group;
    }

    @Override protected void onPause() {
        cancelRun();
        surface.onPause();
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        surface.onResume();
        surface.queueEvent(() -> last = 0);
    }

    private int shader(int type, String asset) throws IOException {
        StringBuilder code = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                getAssets().open(asset, AssetManager.ACCESS_STREAMING), "UTF-8"))) {
            for (String line; (line = reader.readLine()) != null; ) code.append(line).append('\n');
        }
        int shader = glCreateShader(type);
        glShaderSource(shader, code.toString());
        glCompileShader(shader);
        int[] ok = new int[1];
        glGetShaderiv(shader, GL_COMPILE_STATUS, ok, 0);
        if (ok[0] == 0) throw new IOException(asset + ": " + glGetShaderInfoLog(shader));
        return shader;
    }

    private int program(String fragment) throws IOException {
        int program = glCreateProgram();
        int vertex = shader(GL_VERTEX_SHADER, "screen.vert");
        int pixel = shader(GL_FRAGMENT_SHADER, fragment);
        glAttachShader(program, vertex);
        glAttachShader(program, pixel);
        glLinkProgram(program);
        glDeleteShader(vertex);
        glDeleteShader(pixel);
        int[] ok = new int[1];
        glGetProgramiv(program, GL_LINK_STATUS, ok, 0);
        if (ok[0] == 0) throw new IOException(glGetProgramInfoLog(program));
        return program;
    }

    private void fail(String error) {
        failed = true;
        runOnUiThread(() -> {
            cancelRun();
            autoTest.setEnabled(false);
            stats.setText("Ошибка GLES: " + error);
            surface.setRenderMode(GLSurfaceView.RENDERMODE_WHEN_DIRTY);
        });
    }

    @Override public void onSurfaceCreated(GL10 gl, EGLConfig config) {
        failed = false;
        try {
            scene = program("scene.frag");
            scalePass = program("scale.frag");
        } catch (IOException e) {
            fail(e.getMessage());
            return;
        }
        int[] ids = new int[1];
        glGenTextures(1, ids, 0);
        texture = ids[0];
        glBindTexture(GL_TEXTURE_2D, texture);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glGenFramebuffers(1, ids, 0);
        fbo = ids[0];
        inputW = 0;
        start = System.nanoTime();
    }

    @Override public void onSurfaceChanged(GL10 gl, int w, int h) {
        if (run != null && (width != w || height != h)) {
            Benchmark interrupted = run;
            run = null;
            runOnUiThread(() -> {
                if (active == interrupted) {
                    cancelRun();
                    Toast.makeText(this, "Размер окна изменился. Повтори тест.", Toast.LENGTH_LONG).show();
                }
            });
        }
        width = w;
        height = h;
        last = 0;
    }

    @Override public void onDrawFrame(GL10 gl) {
        if (failed || width <= 0 || height <= 0) return;
        long now = System.nanoTime();
        if (run != null && run.advance(now)) {
            last = 0;
            if (run.done()) {
                Benchmark finished = run;
                run = null;
                String text = "Lapis Visual Lab 0.2.1 · " + width + "×" + height + "\n"
                        + glGetString(GL_RENDERER) + "\n" + finished.report();
                runOnUiThread(() -> {
                    if (active != finished) return;
                    active = null;
                    getPreferences(MODE_PRIVATE).edit().putString("lastRun", text).apply();
                    setRunning(false);
                    showReport();
                });
            }
        }
        int percent = run == null ? scale : run.scale();
        int w = Math.max(1, width * percent / 100);
        int h = Math.max(1, height * percent / 100);
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        if (w != inputW || h != inputH) {
            glBindTexture(GL_TEXTURE_2D, texture);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, null);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
            if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
                fail("Framebuffer " + w + " × " + h);
                return;
            }
            inputW = w;
            inputH = h;
            last = 0;
        }
        glViewport(0, 0, w, h);
        glUseProgram(scene);
        float seconds = run == null ? (now - start) / 1e9f : run.sceneTime(now);
        if (run != null && seconds == 0f) {
            Benchmark current = run;
            String label = current.label() + "\n" + w + "×" + h + " → " + width + "×" + height;
            runOnUiThread(() -> {
                if (active == current) stats.setText(label);
            });
        }
        glUniform1f(glGetUniformLocation(scene, "seconds"), seconds);
        glUniform1f(glGetUniformLocation(scene, "aspect"), (float)width / height);
        glDrawArrays(GL_TRIANGLES, 0, 3);

        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glViewport(0, 0, width, height);
        glUseProgram(scalePass);
        glUniform1i(glGetUniformLocation(scalePass, "mode"), run == null ? mode : run.mode());
        glDrawArrays(GL_TRIANGLES, 0, 3);
        if (run == null) measure(now);
    }

    private void measure(long now) {
        if (last == 0) {
            window = now;
            samples = 0;
        } else {
            intervals[samples++] = now - last;
        }
        last = now;
        if (now - window < 1_000_000_000L && samples < intervals.length) return;
        Arrays.sort(intervals, 0, samples);
        double p95 = intervals[(int)Math.ceil(samples * 0.95) - 1] / 1e6;
        String report = String.format(Locale.ROOT,
            "LAPIS   /   %d×%d → %d×%d\n%.1f FPS   ·   p95 %.2f мс",
            inputW, inputH, width, height,
            samples * 1e9 / (now - window), p95);
        runOnUiThread(() -> {
            if (active == null && surface.getDisplay() != null) {
                stats.setText(report + "   ·   " + Math.round(surface.getDisplay().getRefreshRate()) + " Гц");
            }
        });
        window = now;
        samples = 0;
    }
}
