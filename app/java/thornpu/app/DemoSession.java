package thornpu.app;

import java.io.IOException;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.TimeUnit;

/**
 * One run of a live demo: starts the root helper (Work.startDemo), connects, says HELLO, then sends the jobs the renderer queues, one at a time,
 * in order, and marks each done with the helper's answer. PING when idle (the helper ends after 30 quiet seconds). Ends on stop(), on any
 * error, or when the helper FAILs a frame; the listener hears why.
 */
final class DemoSession {
    interface Listener {
        void ready(DemoLink.Msg answer);     // on the session's thread

        void ended(String why);              // on the session's thread; why == null: stopped
    }

    /** A frame (FRAME) or a network switch (NET). The renderer reads `answer` once `done`. */
    static final class Job {
        final int type, frame, mult, bank, scores;
        final String net;
        final long index;                     // the renderer's own number for it
        volatile boolean done;
        volatile DemoLink.Msg answer;
        final long madeNs = System.nanoTime();   // when the renderer made it (its brightness just read back)
        volatile long sentNs, doneNs;

        Job(long index, int frame, int mult, int bank, int scores) {
            this.type = DemoLink.FRAME;
            this.index = index;
            this.frame = frame;
            this.mult = mult;
            this.bank = bank;
            this.scores = scores;
            this.net = null;
        }

        Job(String net) {
            this.type = DemoLink.NET;
            this.index = -1;
            this.frame = this.mult = this.bank = this.scores = 0;
            this.net = net;
        }
    }

    private final Work work;
    private final int kind;
    private final String firstNet;
    private final Listener listener;
    private final BlockingQueue<Job> jobs = new ArrayBlockingQueue<>(4);
    private volatile boolean stopped;
    private volatile DemoLink link;
    private Thread thread;

    DemoSession(Work work, int kind, String firstNet, Listener listener) {
        this.work = work;
        this.kind = kind;
        this.firstNet = firstNet;
        this.listener = listener;
    }

    void start() {
        thread = new Thread(this::run, "thor-npu-demo");
        thread.start();
    }

    /** Queues a job; false when the queue is full (the renderer counts it as dropped). */
    boolean submit(Job j) {
        return !stopped && jobs.offer(j);
    }

    boolean stopped() {
        return stopped;
    }

    private volatile String failure;

    /** Ends the run for a reason found outside the session's thread (the renderer's, say): the listener hears it. */
    void fail(String why) {
        if (failure == null) {
            failure = why;
        }
        stop();
    }

    /** Ends the run from any thread: the helper sees the connection close and ends too. */
    void stop() {
        stopped = true;
        DemoLink l = link;
        if (l != null) {
            l.close();
        }
        if (thread != null) {
            thread.interrupt();
        }
    }

    // The helper's own limit on a stalled NPU call is CALL_S = 10 s (demo/serve.c), after which it says why: the app waits past it
    static final int CALL_MS = 12_000;

    /**
     * A stop before the link (a second tap on Start, or leaving at once): the helper demo.sh started waits 15 s for its connection, and a start
     * meanwhile hears "busy demo". So connect once and say BYE (DemoLink.close), and it ends now.
     */
    private void goodbye() {
        boolean interrupted = Thread.interrupted();   // (stop() interrupts this thread; the connection's short waits need it clear)
        try {
            DemoLink.connect(work.dir, 5_000).close();
        } catch (IOException ignored) {
            // (the helper is gone already, or never made its socket)
        }
        if (interrupted) {
            Thread.currentThread().interrupt();
        }
    }

    private void run() {
        String why = null;
        boolean started = false;
        try {
            work.startDemo();
            started = true;
            if (stopped) {
                return;
            }
            link = DemoLink.connect(work.dir, 15_000);
            if (stopped) {
                link.close();
                return;
            }
            DemoLink.Msg hello = new DemoLink.Msg(DemoLink.HELLO);
            hello.a = kind;
            hello.b = DemoLink.SIZE;
            hello.text = firstNet == null ? "" : firstNet;
            DemoLink.Msg r = link.ask(hello, 170_000);   // (the first frame-generation start converts the user's Lossless.dll: up to a minute)
            if (r.type != DemoLink.READY) {
                why = r.type == DemoLink.FAIL ? r.text : "an unexpected answer from the demo's helper";
                return;
            }
            listener.ready(r);
            while (!stopped) {
                Job j = jobs.poll(10, TimeUnit.SECONDS);
                if (j == null) {
                    if (link.ask(new DemoLink.Msg(DemoLink.PING), CALL_MS).type != DemoLink.DONE) {
                        why = "the demo's helper stopped answering";
                        return;
                    }
                    continue;
                }
                DemoLink.Msg m = new DemoLink.Msg(j.type);
                if (j.type == DemoLink.NET) {
                    m.text = j.net;
                } else {
                    m.a = kind == DemoLink.FG ? j.frame : j.scores;
                    m.b = j.mult;
                    m.c = j.bank;
                }
                j.sentNs = System.nanoTime();
                DemoLink.Msg a = link.ask(m, j.type == DemoLink.NET ? 170_000 : CALL_MS);
                j.doneNs = System.nanoTime();
                j.answer = a;
                j.done = true;
                if (a.type == DemoLink.FAIL && j.type != DemoLink.NET) {
                    why = a.text;
                    return;
                }
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (IOException | Root.RootException | RuntimeException e) {
            if (!stopped) {
                why = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            }
        } finally {
            DemoLink l = link;
            if (l != null) {
                l.close();
            } else if (started) {
                goodbye();
            }
            stopped = true;
            listener.ended(failure != null ? failure : why);
        }
    }
}
