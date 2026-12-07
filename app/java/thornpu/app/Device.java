package thornpu.app;

/**
 * The device this kit is made for, by AYN's own maker and model properties (Build.MANUFACTURER and Build.MODEL, which an ordinary app reads
 * without root), both required, as the scripts' own check (scripts/identity.sh). On anything else the app never asks the root service for
 * anything ({@link Root} refuses), its steps and demos stay off, and it only reads. The chip's own fields are shown, never required: they are
 * known from one unit only.
 */
final class Device {
    static final String MAKER = "AYN";
    static final String MODEL = "AYN Thor";

    private Device() {}

    static boolean isThor(String maker, String model) {
        return MAKER.equals(maker) && MODEL.equals(model);
    }

    /**
     * Another AYN device: the maker AYN in any case, alone or as the first word, and not the Thor. These share the Thor's kernel family, where
     * a refused compute-DSP start panics the kernel, and are the likeliest to have their compute DSP switched off, which an app cannot see
     * without root: the app does not ask their DSP (MainActivity.probeBlocked). Generous on purpose: taking one for AYN only costs an answer.
     */
    static boolean isOtherAyn(String maker, String model) {
        if (maker == null || isThor(maker, model)) {
            return false;
        }
        String m = maker.trim().toLowerCase(java.util.Locale.ROOT);
        return m.equals("ayn") || m.startsWith("ayn ") || m.startsWith("ayn-") || m.startsWith("ayn_");
    }
}
