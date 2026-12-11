package thornpu.app;

/** The identity checks: supported AYN handhelds by exact maker and model; other AYN devices by maker alone. java thornpu.app.DeviceTest */
public final class DeviceTest {
    public static void main(String[] a) {
        int failed = 0;
        String[][] thor = {{"AYN", "AYN Thor"}, {"AYN", "Odin2 Portal"}};
        String[][] not = {{"samsung", "SM-S911B"}, {"AYN", "AYN Odin2"}, {"AYN", "Odin2"}, {"AYN", "Odin2 Mini"},
                          {"AYN", "AYN Odin 2 Portal"}, {"AYN", "Odin 2 Portal"}, {"AYN", "Odin2 Portal "}, {"ayn", "AYN Thor"},
                          {"ayn", "Odin2 Portal"}, {"AYN Thor", "AYN Thor"}, {"AYN", "AYN Thor "}, {"AYN", ""},
                          {"", "AYN Thor"}, {null, "AYN Thor"}, {"AYN", null}, {null, null}, {"QTI", "QCS8550"}};
        for (String[] d : thor) {
            if (!Device.isThor(d[0], d[1])) {
                failed++;
                System.out.println("FAILED: not supported: " + d[0] + " / " + d[1]);
            }
        }
        for (String[] d : not) {
            if (Device.isThor(d[0], d[1])) {
                failed++;
                System.out.println("FAILED: wrongly accepted: " + d[0] + " / " + d[1]);
            }
        }
        if (!"thor".equals(Device.deviceClass("AYN", "AYN Thor"))
                || !"odin2_portal".equals(Device.deviceClass("AYN", "Odin2 Portal"))
                || !"other".equals(Device.deviceClass("AYN", "AYN Odin2"))
                || !"other".equals(Device.deviceClass("samsung", "SM-S911B"))) {
            failed++;
            System.out.println("FAILED: deviceClass mapping");
        }
        // another AYN device (its DSP is not asked): any AYN maker string except the supported models' exact pairs
        String[][] otherAyn = {{"AYN", "AYN Odin2"}, {"AYN", "Odin2 Mini"}, {"AYN", "AYN Odin 2 Portal"}, {"AYN", "Odin 2 Portal"},
                               {"ayn", "AYN Thor"}, {"ayn", "Odin2 Portal"}, {"Ayn", "Odin3"}, {" AYN ", "AYN Thor"},
                               {"AYN", "AYN Thor "}, {"AYN", "Odin2 Portal "}, {"AYN", ""}, {"AYN", null}, {"AYN Thor", "AYN Thor"},
                               {"AYN Technologies", "X"}, {"ayn-tech", "X"}};
        String[][] notOtherAyn = {{"AYN", "AYN Thor"}, {"AYN", "Odin2 Portal"}, {"samsung", "SM-S911B"}, {"QTI", "QCS8550"},
                                  {"", "AYN Thor"}, {null, "AYN Thor"}, {null, null}, {"Aynsley", "X"}, {"rayn", "X"}, {"OnePlus", "AYN"}};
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
