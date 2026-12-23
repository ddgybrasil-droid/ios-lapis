package dev.lapis.display;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Objects;

public final class PeakTest implements Peak.Setting {
    private boolean consent;
    private boolean ignore;
    private String value;

    public boolean allowed() { return consent; }
    public String read() { return value; }
    public boolean write(String next) {
        if (!consent) throw new AssertionError("write without consent");
        if (!ignore) value = next;
        return true;
    }

    private static void check(boolean ok) {
        if (!ok) throw new AssertionError();
    }

    public static void main(String[] args) throws Exception {
        Path dir = Files.createTempDirectory("lapis-test");
        Path file = dir.resolve("peak.saved");
        Peak peak = new Peak(file);
        for (float hz : new float[]{59.94f, 75, 89.99f, 90, 144, 165, Float.NaN}) peak.add(hz);
        check(peak.modes.keySet().toString().equals("[60, 90, 144]"));
        PeakTest system = new PeakTest();
        check(!peak.apply(system, 60) && !peak.saved());
        system.consent = true;
        check(!peak.apply(system, 120) && !peak.saved());
        peak.add(120);
        for (String original : new String[]{null, "", "119.88000", "0", "60.0"}) {
            system.value = original;
            check(peak.apply(system, 60) && "59.94".equals(system.value));
            check(peak.apply(system, 90) && "90.0".equals(system.value));
            check(peak.apply(system, 120));
            Peak restarted = new Peak(file);
            system.consent = false;
            check(!restarted.restore(system) && restarted.saved());
            system.consent = true;
            system.ignore = true;
            check(!restarted.restore(system) && restarted.saved());
            system.ignore = false;
            check(restarted.restore(system) && Objects.equals(system.value, original));
            check(!peak.saved() && !peak.restore(system));
        }
        Files.delete(dir);
        System.out.println("PeakTest passed");
    }
}
