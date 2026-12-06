package thornpu.app;

import android.net.LocalSocket;
import android.net.LocalSocketAddress;
import android.os.ParcelFileDescriptor;
import android.system.ErrnoException;
import android.system.Os;
import java.io.Closeable;
import java.io.File;
import java.io.FileDescriptor;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;

/**
 * The app's side of the live demos' protocol (demo/proto.h has the same numbers): one connection to the root helper that demo.sh starts, and one
 * block of shared memory for the pictures. The memory is made once for the app's process (a memfd sealed against shrinking, as the helper
 * requires) and handed to each helper with HELLO. One thread talks over a link at a time.
 */
final class DemoLink implements Closeable {
    static final int MAGIC = 0x4d444e54;
    static final int HELLO = 1, NET = 2, FRAME = 3, PING = 4, BYE = 5, READY = 16, DONE = 17, FAIL = 18;
    static final int FG = 1, UP = 2;
    static final int MSG = 224;
    static final int W = 1920, H = 1080, MW = 480, MH = 270, REGIONS = 3;
    static final int REGION = MW * MH * 8, SET = REGIONS * REGION, INB = 507 * 4096, OUTB = 3 * SET;
    static final int IN = 0, OUT = 2 * INB, TRUTH = OUT + 2 * OUTB, SIZE = TRUTH + INB;

    private static final int MFD_ALLOW_SEALING = 2, F_ADD_SEALS = 1033, F_SEAL_SHRINK = 2, F_SEAL_GROW = 4;

    /** One message (demo_msg). */
    static final class Msg {
        int type, seq, status, a, b, c, d;
        final float[] f = new float[8];
        String text = "";

        Msg(int type) {
            this.type = type;
        }
    }

    private static FileDescriptor memfd;
    private static ByteBuffer shared;

    /** The shared memory (direct, little-endian), made the first time. */
    static synchronized ByteBuffer memory() throws IOException {
        if (shared == null) {
            try {
                FileDescriptor fd = Os.memfd_create("thor-npu-demo", MFD_ALLOW_SEALING);
                Os.ftruncate(fd, SIZE);
                Os.fcntlInt(fd, F_ADD_SEALS, F_SEAL_SHRINK | F_SEAL_GROW);
                ByteBuffer b;
                try (ParcelFileDescriptor p = ParcelFileDescriptor.dup(fd);
                     RandomAccessFile f = new RandomAccessFile("/proc/self/fd/" + p.getFd(), "rw")) {
                    b = f.getChannel().map(FileChannel.MapMode.READ_WRITE, 0, SIZE);   // (the mapping outlives the descriptor)
                }
                b.order(ByteOrder.LITTLE_ENDIAN);
                memfd = fd;
                shared = b;
            } catch (ErrnoException e) {
                throw new IOException("no shared memory for the demo (" + e.getMessage() + ")", e);
            }
        }
        return shared;
    }

    private final LocalSocket socket;
    private final InputStream in;
    private final OutputStream out;
    private int seq;

    private DemoLink(LocalSocket socket) throws IOException {
        this.socket = socket;
        this.in = socket.getInputStream();
        this.out = socket.getOutputStream();
    }

    /** Connects to the helper's socket in the app's folder (demo.sh returns before the helper listens: it is tried for a while). */
    static DemoLink connect(File folder, long timeoutMs) throws IOException {
        memory();
        String path = new File(folder, "demo.sock").getAbsolutePath();
        long end = System.currentTimeMillis() + timeoutMs;
        IOException last = null;
        while (System.currentTimeMillis() < end) {
            LocalSocket s = new LocalSocket(LocalSocket.SOCKET_SEQPACKET);
            try {
                s.connect(new LocalSocketAddress(path, LocalSocketAddress.Namespace.FILESYSTEM));
                if (s.getPeerCredentials().getUid() != 0) {
                    s.close();
                    throw new IOException("the demo's socket is not the root helper's");
                }
                return new DemoLink(s);
            } catch (IOException e) {
                last = e;
                try {
                    s.close();
                } catch (IOException ignored) {
                    // (closing a socket that never connected)
                }
                if (e.getMessage() != null && e.getMessage().startsWith("the demo's socket")) {
                    throw e;
                }
            }
            try {
                Thread.sleep(100);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new IOException("interrupted");
            }
        }
        throw new IOException("the demo's helper did not answer" + (last == null ? "" : " (" + last.getMessage() + ")"));
    }

    /** Sends m (with the shared memory for HELLO) and waits for its answer: READY, DONE or FAIL (the caller looks at the type). */
    Msg ask(Msg m, int timeoutMs) throws IOException {
        m.seq = ++seq;
        ByteBuffer b = ByteBuffer.allocate(MSG).order(ByteOrder.LITTLE_ENDIAN);
        b.putInt(MAGIC).putInt(m.type).putInt(m.seq).putInt(m.status).putInt(m.a).putInt(m.b).putInt(m.c).putInt(m.d);
        for (float v : m.f) {
            b.putFloat(v);
        }
        byte[] t = m.text.getBytes(StandardCharsets.UTF_8);
        b.put(t, 0, Math.min(t.length, 159));
        if (m.type == HELLO) {
            socket.setFileDescriptorsForSend(new FileDescriptor[] {memfd});
        }
        try {
            out.write(b.array());   // (one write is one message on this socket)
        } finally {
            socket.setFileDescriptorsForSend(null);
        }
        socket.setSoTimeout(timeoutMs);
        byte[] got = new byte[MSG];
        int n = in.read(got);   // (one read takes one whole message)
        if (n != MSG) {
            throw new IOException(n < 0 ? "the demo's helper ended" : "a broken message from the demo's helper");
        }
        ByteBuffer r = ByteBuffer.wrap(got).order(ByteOrder.LITTLE_ENDIAN);
        if (r.getInt() != MAGIC) {
            throw new IOException("a broken message from the demo's helper");
        }
        Msg a = new Msg(r.getInt());
        a.seq = r.getInt();
        a.status = r.getInt();
        a.a = r.getInt();
        a.b = r.getInt();
        a.c = r.getInt();
        a.d = r.getInt();
        for (int i = 0; i < 8; i++) {
            a.f[i] = r.getFloat();
        }
        int len = 0;
        while (len < 160 && got[64 + len] != 0) {
            len++;
        }
        a.text = new String(got, 64, len, StandardCharsets.UTF_8);
        if (a.seq != m.seq) {
            throw new IOException("the demo's helper answered another message");
        }
        return a;
    }

    @Override
    public void close() {
        try {
            Msg bye = new Msg(BYE);
            bye.seq = ++seq;
            ByteBuffer b = ByteBuffer.allocate(MSG).order(ByteOrder.LITTLE_ENDIAN);
            b.putInt(MAGIC).putInt(BYE).putInt(bye.seq);
            out.write(b.array());
        } catch (IOException ignored) {
            // (the helper may be gone already)
        }
        try {
            socket.close();
        } catch (IOException ignored) {
            // (nothing to do)
        }
    }
}
