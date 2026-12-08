package thornpu.app;

/**
 * Frame generation's screen refreshes as slots (FgRenderer): which refresh each draw is. The main thread's Choreographer stores each vsync
 * time and the GL thread reads the latest one at each draw. The slot of the latest time seen advances by the refreshes since the time
 * before it, never by a nominal period times the whole run, which drifts. A draw that finds no new time is the next slot: it came before
 * the main thread stored this refresh's time, or the main thread is held up. The next new time then adds only the refreshes since the last
 * new time. 0.7.0 counted from each draw's own last reading instead, so one stale reading counted its gap twice: 120 frames shown and 137
 * slots a second on a 120 Hz screen, which ran the game too fast for the NPU (the Thor, 2026-12-08).
 */
final class Slots {
    private long lastV = Long.MIN_VALUE, vSlot, last = -1;

    /** This draw's slot, from 0: v is the latest vsync time the main thread stored (ns, not 0), per the screen's period (ns). */
    long next(long v, long per) {
        if (lastV == Long.MIN_VALUE) {
            lastV = v;
            vSlot = 0;
        } else if (v != lastV) {
            vSlot += Math.max(1, Math.round((double) (v - lastV) / per));
            lastV = v;
        }
        last = Math.max(last + 1, vSlot);   // (never behind the last draw; a draw beyond the next slot means refreshes missed)
        return last;
    }
}
