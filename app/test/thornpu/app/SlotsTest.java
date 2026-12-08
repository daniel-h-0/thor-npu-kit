package thornpu.app;

/**
 * The frame-generation demo's refresh count (Slots) on simulated screens: each draw presents a known refresh and reads the vsync time the main
 * thread last stored, which may be that refresh's, an older one's (stale) or held (the main thread busy). The slots must follow the true
 * refreshes: no slot counted twice, a missed refresh counted once. java thornpu.app.SlotsTest
 */
public final class SlotsTest {
    private static final long PER = 1_000_000_000L / 120;   // (the period the app is told: 120 Hz)
    private static final long T0 = 123_456_789_000L;
    private static int failed;

    private static long time(long refresh, double hz) {
        return T0 + Math.round(refresh * 1e9 / hz);
    }

    /**
     * One run: draw i presents true refresh r[i] and reads v[i]. exact: every slot equals its refresh (from the first); otherwise each slot
     * may be one behind it and the last must equal it. late: the refreshes the slots skip in all.
     */
    private static void check(String name, long[] r, long[] v, boolean exact, long late) {
        Slots s = new Slots();
        long prev = -1, skipped = 0, slot = -1;
        for (int i = 0; i < r.length; i++) {
            slot = s.next(v[i], PER);
            long truth = r[i] - r[0];
            if (slot <= prev) {
                fail(name, "draw " + i + ": slot " + slot + " not after " + prev);
                return;
            }
            if (prev >= 0) {
                skipped += slot - prev - 1;
            }
            if (exact ? slot != truth : slot > truth || slot < truth - 1) {
                fail(name, "draw " + i + ": slot " + slot + ", refresh " + truth);
                return;
            }
            prev = slot;
        }
        if (slot != r[r.length - 1] - r[0]) {
            fail(name, "last slot " + slot + ", refresh " + (r[r.length - 1] - r[0]));
        } else if (skipped != late) {
            fail(name, skipped + " refreshes skipped, " + late + " wanted");
        } else {
            System.out.println("ok: " + name);
        }
    }

    private static void fail(String name, String why) {
        failed++;
        System.out.println("FAILED: " + name + ": " + why);
    }

    public static void main(String[] a) {
        int n = 2000;
        long[] r = new long[n], v = new long[n];

        for (int i = 0; i < n; i++) {
            r[i] = i;
            v[i] = time(i, 120);
        }
        check("steady at 120 Hz", r, v, true, 0);

        for (int i = 0; i < n; i++) {
            v[i] = time(i, 120) + ((i * 7919L) % 2001 - 1000) * 1000;   // (up to 1 ms early or late)
        }
        check("vsync times jittered by up to 1 ms", r, v, true, 0);

        for (int i = 0; i < n; i++) {
            v[i] = time(i % 8 == 3 ? i - 1 : i, 120);
        }
        check("a stale time every 8th draw (0.7.0 counted 135 a second here)", r, v, true, 0);

        for (int i = 0; i < n; i++) {
            v[i] = time(i % 2 == 1 ? i - 1 : i, 120);
        }
        check("a stale time every other draw", r, v, true, 0);

        for (int i = 0; i < n; i++) {
            v[i] = time(i > 100 && i <= 160 ? 100 : i, 120);
        }
        check("the main thread held for 60 refreshes", r, v, true, 0);

        for (int i = 0; i < n; i++) {
            r[i] = i < 100 ? i : i + 5;
            v[i] = time(r[i], 120);
        }
        check("the GL thread misses 5 refreshes", r, v, true, 5);

        for (int i = 0; i < n; i++) {
            r[i] = i < 100 ? i : i < 300 ? i + 5 : i + 7;
            v[i] = time(i == 100 ? r[i] - 1 : i % 5 == 2 ? r[i] - 1 : r[i], 120);   // (the first draw after the gap reads the time before)
        }
        check("stale times and two missed stretches (5 and 2)", r, v, false, 7);

        int hour = 120 * 3600 + 180;   // (an hour of a screen at 120.05 Hz)
        long[] rh = new long[hour], vh = new long[hour];
        for (int i = 0; i < hour; i++) {
            rh[i] = i;
            vh[i] = time(i, 120.05);
        }
        check("an hour at 120.05 Hz, told 120", rh, vh, true, 0);

        if (failed > 0) {
            System.exit(1);
        }
        System.out.println("the slot tests pass");
    }
}
