package dev.lapis.visual;

import java.util.Arrays;
import java.util.Locale;
import java.util.function.DoubleSupplier;

/** One run on the render thread. Times are monotonic nanoseconds. */
final class Benchmark {
    static final int[] SCALES = {50, 65, 78, 100};
    static final int STEPS = SCALES.length * 2;
    private static final long SECOND = 1_000_000_000L;
    private final DoubleSupplier refreshRate;
    private final StringBuilder rows = new StringBuilder();
    private long[] intervals = new long[1024];
    private int step, count;
    private long warmStart, first, previous;
    private boolean started, measuring;

    Benchmark(DoubleSupplier refreshRate) {
        this.refreshRate = refreshRate;
    }

    int scale() { return SCALES[step / 2]; }
    // Alternate the order to avoid always measuring one filter after the other.
    int mode() { return (step ^ (step / 2)) & 1; }
    boolean done() { return step == STEPS; }
    String label() {
        return (step + 1) + "/" + STEPS + "  ·  " + scale() + "%  ·  "
                + (mode() == 0 ? "Линейный" : "Lapis");
    }

    float sceneTime(long now) {
        if (!started) {
            warmStart = now;
            started = true;
        }
        return (now - warmStart) / 1e9f;
    }

    // Consume the interval ending at this callback, before switching filters.
    boolean advance(long now) {
        if (!started || now - warmStart < SECOND) return false;
        if (!measuring) {
            measuring = true;
            first = previous = now;
            return false;
        }
        if (now <= previous) return false;
        if (count == intervals.length) intervals = Arrays.copyOf(intervals, count * 2);
        intervals[count++] = now - previous;
        previous = now;
        long elapsed = now - first;
        if (elapsed < 4 * SECOND) return false;
        Arrays.sort(intervals, 0, count);
        rows.append(String.format(Locale.ROOT, "%s: %.1f FPS · %.2f / %.2f мс · %.1f Гц · n=%d\n",
                label(), count * 1e9 / elapsed, percentile(95), percentile(99),
                refreshRate.getAsDouble(), count));
        step++;
        measuring = false;
        started = false;
        count = 0;
        return true;
    }

    private double percentile(int percent) {
        return intervals[(count * percent - 1) / 100] / 1e6;
    }

    String report() {
        if (!done()) throw new IllegalStateException("Run incomplete");
        return "FPS · p95 / p99 интервалов · Гц в конце этапа · число интервалов\n" + rows;
    }
}
