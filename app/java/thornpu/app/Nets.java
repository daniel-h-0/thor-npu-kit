package thornpu.app;

/**
 * The networks the app carries (demo/nets, a .net file each): the helper's name for each (its file, without .net), the name shown, its widest layer
 * in channels (tests/test_qnncheck.py reads it from the file) and its row in the Upscaling tab's picker. Plain Java, so the tests run on a PC.
 */
final class Nets {
    /**
     * The widest layer the Thor tested computes exactly: its tensor unit gets some outputs of wider convolutions wrong, now and then (about
     * one byte in 12,000), which shows as flicker. Another unit may compute them right, so such a network is offered all the same, and Check
     * QNN measures it on the device at hand.
     */
    static final int EXACT_CHANNELS = 16;

    static final Nets[] ALL = {
        new Nets("fsrcnnx-16-0-4-1", "FSRCNNX 16-0-4-1", 16, 0),
        new Nets("artcnn-c4f16", "ArtCNN C4F16", 16, 0),
    };

    final String id, name;
    final int channels, row;

    private Nets(String id, String name, int channels, int row) {
        this.id = id;
        this.name = name;
        this.channels = channels;
        this.row = row;
    }

    boolean wide() {
        return channels > EXACT_CHANNELS;
    }

    /** What the Thor tested does with this network's layers, or null if they are within what it computes exactly. */
    String wideNote() {
        return wide() ? "Layers " + channels + " channels wide: the Thor tested gets some outputs wider than " + EXACT_CHANNELS
                + " channels wrong now and then, which shows as flicker. Another unit may not. Check QNN (This device) measures this one." : null;
    }

    static Nets of(String id) {
        for (Nets n : ALL) {
            if (n.id.equals(id)) {
                return n;
            }
        }
        return null;
    }

    /** The name shown for a helper's network name (the name itself if the app does not carry it). */
    static String title(String id) {
        Nets n = of(id);
        return n != null ? n.name : id;
    }

    static String[] names() {
        String[] s = new String[ALL.length];
        for (int i = 0; i < s.length; i++) {
            s[i] = ALL[i].name;
        }
        return s;
    }

    static int[] rows() {
        int[] r = new int[ALL.length];
        for (int i = 0; i < r.length; i++) {
            r[i] = ALL[i].row;
        }
        return r;
    }
}
