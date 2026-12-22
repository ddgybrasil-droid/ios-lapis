package dev.lapis.visual;

import android.app.Activity;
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
    private final int[] scales = {50, 65, 78, 100};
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
        stats.setMinLines(2);
        stats.setText("LAPIS  /  Запуск тестовой сцены…");
        root.addView(stats);
        surface = new GLSurfaceView(this);
        surface.setEGLContextClientVersion(3);
        surface.setRenderer(this);
        root.addView(surface, new LinearLayout.LayoutParams(-1, 0, 1));
        root.addView(controls(new String[]{"Линейный", "Lapis", "Сравнить"}, 2, false));
        root.addView(controls(new String[]{"50%", "65%", "78%", "100%"}, 1, true));
        Display.Mode current = getDisplay().getMode();
        float peak = current.getRefreshRate();
        for (Display.Mode option : getDisplay().getSupportedModes()) {
            if (option.getPhysicalWidth() == current.getPhysicalWidth()
                    && option.getPhysicalHeight() == current.getPhysicalHeight()) {
                peak = Math.max(peak, option.getRefreshRate());
            }
        }
        final float requested = peak;
        CheckBox highRate = new CheckBox(this);
        highRate.setText("Запросить " + Math.round(peak) + " Гц для теста");
        highRate.setOnCheckedChangeListener((button, enabled) -> {
            WindowManager.LayoutParams params = getWindow().getAttributes();
            params.preferredRefreshRate = enabled ? requested : 0;
            getWindow().setAttributes(params);
            surface.queueEvent(() -> last = 0);
        });
        root.addView(highRate);
        setContentView(root);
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
            group.addView(choice, new RadioGroup.LayoutParams(0, -2, 1));
        }
        group.check(group.getChildAt(selected).getId());
        group.setOnCheckedChangeListener((g, id) -> {
            int index = g.indexOfChild(g.findViewById(id));
            if (index < 0) return;
            surface.queueEvent(() -> {
                if (resolution) scale = scales[index];
                else mode = index;
                last = 0;
            });
        });
        return group;
    }

    @Override protected void onPause() {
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
        width = w;
        height = h;
        last = 0;
    }

    @Override public void onDrawFrame(GL10 gl) {
        if (failed || width <= 0 || height <= 0) return;
        int w = Math.max(1, width * scale / 100);
        int h = Math.max(1, height * scale / 100);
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
        long now = System.nanoTime();
        glViewport(0, 0, w, h);
        glUseProgram(scene);
        glUniform1f(glGetUniformLocation(scene, "seconds"), (now - start) / 1e9f);
        glUniform1f(glGetUniformLocation(scene, "aspect"), (float)width / height);
        glDrawArrays(GL_TRIANGLES, 0, 3);

        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glViewport(0, 0, width, height);
        glUseProgram(scalePass);
        glUniform1i(glGetUniformLocation(scalePass, "mode"), mode);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        measure(now);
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
            inputW, inputH, width, height, samples * 1e9 / (now - window), p95);
        runOnUiThread(() -> {
            if (surface.getDisplay() != null) {
                stats.setText(report + "   ·   " + Math.round(surface.getDisplay().getRefreshRate()) + " Гц");
            }
        });
        window = now;
        samples = 0;
    }
}
