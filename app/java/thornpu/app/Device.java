package thornpu.app;

/**
 * The devices this kit is made for, by AYN's own maker and model properties (Build.MANUFACTURER and Build.MODEL, which an ordinary app reads
 * without root), both required, as the scripts' own check (scripts/identity.sh). Currently AYN Thor and Odin2 Portal (same QCS_KALAMAP-3-AC
 * silicon, subset_parts=8000, and Android 13 5.15 kernel family). On anything else the app never asks the root service for anything
 * ({@link Root} refuses), its steps and demos stay off, and it only reads.
 */
final class Device {
    static final String MAKER = "AYN";
    static final String MODEL = "AYN Thor";
    static final String ODIN2_PORTAL = "Odin2 Portal";

    private Device() {}

    /** True for any supported AYN handheld (AYN Thor or Odin2 Portal). */
    static boolean isThor(String maker, String model) {
        return MAKER.equals(maker) && (MODEL.equals(model) || ODIN2_PORTAL.equals(model));
    }

    /** Community dataset device_class for this maker/model pair: "thor", "odin2_portal", or "other". */
    static String deviceClass(String maker, String model) {
        if (!MAKER.equals(maker)) {
            return "other";
        }
        if (MODEL.equals(model)) {
            return "thor";
        }
        if (ODIN2_PORTAL.equals(model)) {
            return "odin2_portal";
        }
        return "other";
    }

    /**
     * Another AYN device: the maker AYN in any case, alone or as the first word, and not a supported model (AYN Thor or Odin2 Portal). These
     * share the kernel family, where a refused compute-DSP start panics the kernel, and are the likeliest to have their compute DSP switched
     * off, which an app cannot see without root: the app does not ask their DSP (MainActivity.probeBlocked). Generous on purpose: taking one
     * for AYN only costs an answer.
     */
    static boolean isOtherAyn(String maker, String model) {
        if (maker == null || isThor(maker, model)) {
            return false;
        }
        String m = maker.trim().toLowerCase(java.util.Locale.ROOT);
        return m.equals("ayn") || m.startsWith("ayn ") || m.startsWith("ayn-") || m.startsWith("ayn_");
    }
}
