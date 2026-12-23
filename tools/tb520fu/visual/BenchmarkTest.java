package dev.lapis.visual;

/** Host-side deterministic callback traces; no Android device required. */
public final class BenchmarkTest {
    private static void check(boolean condition) {
        if (!condition) throw new AssertionError();
    }

    public static void main(String[] args) {
        int[] reads = {0};
        Benchmark run = new Benchmark(() -> ++reads[0] == 1 ? 144 : 120);
        try {
            run.report();
            throw new AssertionError("partial result");
        } catch (IllegalStateException expected) {
            // Stopped runs must not replace a completed report.
        }
        int[] scales = {50, 50, 65, 65, 78, 78, 100, 100};
        long now = -1;
        for (int step = 0; step < scales.length; step++) {
            check(run.scale() == scales[step]);
            check(run.mode() == (step % 4 == 1 || step % 4 == 2 ? 1 : 0));
            check(run.sceneTime(now) == 0);
            check(!run.advance(now + 999_999_999L));
            now += 1_000_000_000L;
            check(!run.advance(now));
            check(!run.advance(now)); // same timestamp is not an interval
            int n = step == 0 ? 100 : step == 1 ? 2000 : 400;
            for (int i = 0; i < n; i++) {
                // Exactly four seconds: 94 × 39 ms + 4 × 50 ms + 2 × 67 ms.
                long delta = step == 0 ? (i < 94 ? 39 : i < 98 ? 50 : 67) : 4000 / n;
                now += delta * 1_000_000L;
                check(run.advance(now) == (i + 1 == n));
            }
            check(reads[0] == step + 1);
        }
        check(run.done());
        String report = run.report();
        check(report.contains("25.0 FPS · 50.00 / 67.00 мс · 144.0 Гц · n=100"));
        check(report.contains("500.0 FPS · 2.00 / 2.00 мс · 120.0 Гц · n=2000"));
        check(report.contains("100.0 FPS · 10.00 / 10.00 мс · 120.0 Гц · n=400"));
        System.out.println("Verified timing, warm-up, step order and report for all eight stages.");
    }
}
