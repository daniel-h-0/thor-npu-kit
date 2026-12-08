package thornpu.app;

/**
 * The networks the app carries (demo/nets, a .net file each): the helper's name for each (its file, without .net), the name shown, its widest layer
 * in channels (tests/test_qnncheck.py reads it from the file), its row in the Upscaling tab's picker, and whether it uses an experimental
 * slot-masked layout. Plain Java, so the tests run on a PC.
 */
final class Nets {
    static final int NOTE_INFO = 0, NOTE_GOOD = 1, NOTE_WARN = 2, NOTE_BAD = 3;

    static final Nets[] ALL = {
        new Nets("fsrcnnx-16-0-4-1", "FSRCNNX 16-0-4-1", 16, 0, false),
        new Nets("artcnn-c4f16", "ArtCNN C4F16", 16, 0, false),
        new Nets("sesr-m5", "SESR M5", 16, 1, false),
        new Nets("sesr-m7", "SESR M7", 16, 1, false),
        new Nets("sesr-m11", "SESR M11", 16, 1, false),
        new Nets("quicksrnet-small", "QuickSRNet S", 32, 2, false),
        new Nets("quicksrnet-medium", "QuickSRNet M", 32, 2, false),
        new Nets("quicksrnet-large", "QuickSRNet L", 64, 2, false),
        new Nets("quicksrnet-small-guard", "QuickSRNet S, guarded", 36, 3, true),
        new Nets("quicksrnet-medium-guard", "QuickSRNet M, guarded", 36, 3, true),
    };

    final String id, name;
    final int channels, row;
    /**
     * Experimental slot-masked layout leaving channel slots 7, 15, 23 and 31 idle (zero weights in and out). That worked around one observed Thor
     * defect pattern; another unit may not need it or may have different faulty slots (tests/test_qnncheck.py reads the zeros from the file).
     */
    final boolean guarded;

    private Nets(String id, String name, int channels, int row, boolean guarded) {
        this.id = id;
        this.name = name;
        this.channels = channels;
        this.row = row;
        this.guarded = guarded;
    }

    /** Severity of the picker note for this network given this device's Check QNN result (if any). */
    int noteKind(QnnCheck measured) {
        QnnCheck.Entry e = measured == null ? null : measured.entry(id);
        if (e == null) {
            return NOTE_INFO;
        }
        if (e.status == QnnCheck.Entry.OK) {
            return NOTE_GOOD;
        }
        if (e.status == QnnCheck.Entry.FAILED) {
            return NOTE_WARN;
        }
        if (e.status == QnnCheck.Entry.REFUSED) {
            return NOTE_BAD;
        }
        return NOTE_INFO;
    }

    /** Under the Upscaling picker: this device's Check QNN measurement when available, or unit-neutral layout facts until checked. */
    String note(QnnCheck measured) {
        QnnCheck.Entry e = measured == null ? null : measured.entry(id);
        if (e != null) {
            String layout = guarded ? " Masked layout (slots 7, 15, 23 and 31 idle)." : "";
            if (e.status == QnnCheck.Entry.OK) {
                return "Verified exact on this device" + (e.ms != null ? " (" + e.ms + " ms QNN execute)" : "") + "." + layout;
            }
            if (e.status == QnnCheck.Entry.FAILED) {
                StringBuilder s = new StringBuilder("Check QNN found wrong outputs on this device");
                if (e.largestDiff > 0 && e.repeatsDiffer) {
                    s.append(" (largest layer diff ").append(e.largestDiff).append("; outputs differed between repeats)");
                } else if (e.largestDiff > 0) {
                    s.append(" (largest layer diff ").append(e.largestDiff).append(')');
                } else if (e.repeatsDiffer) {
                    s.append(" (outputs differed between repeats)");
                }
                return s.append(": may flicker or show artifacts.").append(layout).toString();
            }
            if (e.status == QnnCheck.Entry.REFUSED) {
                return "Check QNN: " + e.detail + ".";
            }
            return "Not tested in the last Check QNN run (" + channels + "-channel layers)." + layout;
        }
        if (guarded) {
            return "Widest layer: " + channels + " channels, leaving slots 7, 15, 23 and 31 idle (an experimental layout for one observed Thor "
                    + "defect; another unit may not need it or may differ). Run Check QNN under This device to test this unit.";
        }
        return "Widest layer: " + channels + " channels. Not yet verified on this device: run Check QNN under This device to test accuracy.";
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
