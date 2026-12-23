package dev.lapis.display;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Map;
import java.util.Objects;
import java.util.TreeMap;

final class Peak {
    final Map<Integer, Float> modes = new TreeMap<>();
    private final Path backup;

    interface Setting {
        boolean allowed();
        String read();
        boolean write(String value);
    }

    Peak(Path backup) {
        this.backup = backup;
    }

    void add(float hz) {
        for (int label : new int[]{60, 90, 120, 144}) {
            // Accept fractional timings but write the actual advertised rate.
            if (Math.abs(hz - label) < 0.5f) {
                modes.merge(label, hz, (a, b) ->
                    Math.abs(a - label) < Math.abs(b - label) ? a : b);
            }
        }
    }

    boolean saved() {
        return Files.exists(backup);
    }

    boolean apply(Setting setting, int label) throws IOException {
        if (!setting.allowed() || !modes.containsKey(label)) return false;
        if (!saved()) {
            String original = setting.read();
            Path temp = backup.resolveSibling("peak.tmp");
            // Separate an unset key from an empty or nonstandard OEM value.
            Files.write(temp, (original == null ? "-" : "+" + original)
                    .getBytes(StandardCharsets.UTF_8));
            Files.move(temp, backup, StandardCopyOption.ATOMIC_MOVE);
        }
        return checkedWrite(setting, modes.get(label).toString());
    }

    boolean restore(Setting setting) throws IOException {
        if (!setting.allowed() || !saved()) return false;
        String data = new String(Files.readAllBytes(backup), StandardCharsets.UTF_8);
        if (!data.equals("-") && !data.startsWith("+")) return false;
        if (!checkedWrite(setting, data.equals("-") ? null : data.substring(1))) return false;
        Files.delete(backup);
        return true;
    }

    private static boolean checkedWrite(Setting setting, String value) {
        return (Objects.equals(setting.read(), value) || setting.write(value))
                && Objects.equals(setting.read(), value);
    }
}
