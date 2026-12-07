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
}
