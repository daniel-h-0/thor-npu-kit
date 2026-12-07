package thornpu.app;

/** The identity check: AYN's maker and model, both, exactly. java thornpu.app.DeviceTest */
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
        if (failed > 0) {
            System.exit(1);
        }
        System.out.println("Device tests passed");
    }
}
