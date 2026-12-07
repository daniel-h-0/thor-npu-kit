package thornpu.app;

/** The identity checks: the Thor by AYN's maker and model, both, exactly; another AYN device by the maker alone. java thornpu.app.DeviceTest */
public final class DeviceTest {
    public static void main(String[] a) {
        int failed = 0;
        String[][] thor = {{"AYN", "AYN Thor"}};
        String[][] not = {{"samsung", "SM-S911B"}, {"AYN", "AYN Odin2"}, {"AYN", "AYN Odin 2 Portal"}, {"ayn", "AYN Thor"}, {"AYN Thor", "AYN Thor"},
                          {"AYN", "AYN Thor "}, {"AYN", ""}, {"", "AYN Thor"}, {null, "AYN Thor"}, {"AYN", null}, {null, null}, {"QTI", "QCS8550"}};
        for (String[] d : thor) {
            if (!Device.isThor(d[0], d[1])) {
                failed++;
                System.out.println("FAILED: not a Thor: " + d[0] + " / " + d[1]);
            }
        }
        for (String[] d : not) {
            if (Device.isThor(d[0], d[1])) {
                failed++;
                System.out.println("FAILED: taken for a Thor: " + d[0] + " / " + d[1]);
            }
        }
        // another AYN device (its DSP is not asked): any AYN maker string but the Thor's exact pair
        String[][] otherAyn = {{"AYN", "AYN Odin2"}, {"AYN", "AYN Odin 2 Portal"}, {"ayn", "AYN Thor"}, {"Ayn", "Odin3"}, {" AYN ", "AYN Thor"},
                               {"AYN", "AYN Thor "}, {"AYN", ""}, {"AYN", null}, {"AYN Thor", "AYN Thor"}, {"AYN Technologies", "X"}, {"ayn-tech", "X"}};
        String[][] notOtherAyn = {{"AYN", "AYN Thor"}, {"samsung", "SM-S911B"}, {"QTI", "QCS8550"}, {"", "AYN Thor"}, {null, "AYN Thor"},
                                  {null, null}, {"Aynsley", "X"}, {"rayn", "X"}, {"OnePlus", "AYN"}};
        for (String[] d : otherAyn) {
            if (!Device.isOtherAyn(d[0], d[1])) {
                failed++;
                System.out.println("FAILED: not taken for another AYN device: " + d[0] + " / " + d[1]);
            }
        }
        for (String[] d : notOtherAyn) {
            if (Device.isOtherAyn(d[0], d[1])) {
                failed++;
                System.out.println("FAILED: taken for another AYN device: " + d[0] + " / " + d[1]);
            }
        }
        if (failed > 0) {
            System.exit(1);
        }
        System.out.println("Device tests passed");
    }
}
