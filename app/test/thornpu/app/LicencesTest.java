package thornpu.app;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;

/**
 * The Licences screen's list (Licences), read from the copy app/build.ps1 just wrote for this build (out/assets/licenses, as the APK carries it)
 * and from the inventory itself: every part is read, every text it names is beside the list with the sha256 the list gives.
 * java thornpu.app.LicencesTest <out/assets/licenses> <app/licenses/index>
 */
public final class LicencesTest {
    static int failed;

    static void check(boolean ok, String what) {
        if (!ok) {
            failed++;
            System.out.println("FAILED: " + what);
        }
    }

    static String read(File f) throws Exception {
        return new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8);
    }

    static String sha256(File f) throws Exception {
        StringBuilder s = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(f.toPath()))) {
            s.append(String.format("%02x", b & 0xff));
        }
        return s.toString();
    }

    static boolean refused(String text) {
        try {
            Licences.parse(text);
            return false;
        } catch (IllegalArgumentException e) {
            return true;
        }
    }

    public static void main(String[] a) throws Exception {
        File folder = new File(a[0]);
        String built = read(new File(folder, "index"));
        Licences l = Licences.parse(built);
        int names = 0;
        for (String line : built.split("\n")) {
            names += line.startsWith("name: ") ? 1 : 0;
        }
        check(l.parts.size() == names && names >= 10, "every part read: " + l.parts.size() + " of " + names);
        check(l.kit.get("version") != null && l.kit.get("commit") != null && l.kit.get("qnn") != null, "the build's version, commit and qnn");
        check(l.kit.get("source").contains("https://github.com/daniel-h-0/thor-npu-kit/tree/v" + l.kit.get("version")), "the source at the tag");
        check(new File(folder, Licences.NOTICE).isFile(), "NOTICE.txt beside it");
        check(l.kit.get("permission") != null && l.kit.get("permission").contains("section 7"), "the GPL-3 section 7 permission for QNN");
        for (Licences.Part p : l.parts) {
            check(p.declared(), p.name + ": a declared licence");
        }
        for (Licences.Part p : l.parts) {
            for (String t : p.texts) {
                File f = new File(folder, t);
                check(f.isFile() && sha256(f).equals(l.texts.get(t)), p.name + ": " + t + " beside the list as pinned");
            }
        }
        boolean qnn = "yes".equals(l.kit.get("qnn"));
        check(qnn == new File(folder, "QAIRT-LICENSE.pdf").isFile(), "QAIRT's licence exactly when QNN is in");
        Licences inventory = Licences.parse(read(new File(a[1])));
        check(inventory.parts.size() == l.parts.size() + (qnn ? 0 : 1), "the inventory's parts: this build's, and QNN's without it");

        check(refused("  x\nkit: k\nsource: s\n"), "a continuation first");
        check(refused("source: s\n"), "no kit first");
        check(refused("kit: k\nsource: s\n\nname: n\nfiles: f\nlicence: MIT\ntexts:\nholder: h\nsource: s\nchanges: c\n"), "a licence with no text");
        check(refused("kit: k\nsource: s\n\nname: n\nfiles: f\nlicence: MIT\ntexts: x.txt\nholder: h\nsource: s\nchanges: c\n"), "an unknown text");
        check(!refused("kit: k\nsource: s\n\nname: n\nfiles: f\nlicence: not yet declared\ntexts:\nholder: h\nsource: s\nchanges: c\n"),
                "an undeclared licence with no text");

        System.out.println(failed == 0 ? "Licences tests: all passed (" + l.parts.size() + " parts)" : "Licences tests: " + failed + " failed");
        System.exit(failed == 0 ? 0 : 1);
    }
}
