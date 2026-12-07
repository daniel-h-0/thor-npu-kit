package thornpu.app;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The APK's own copy of app/licenses/index (assets/licenses/index, which tools/licences.py writes for each build): the kit's header, every
 * part of the app with its licence, holder, source and changes, and the licence texts beside it. Plain Java, so it is tested on the PC.
 */
final class Licences {
    static final String FOLDER = "licenses/";
    static final String NOTICE = "NOTICE.txt";
    static final String UNDECLARED = "not yet declared";

    static final class Part {
        final String name, files, licence, holder, source, changes, note;
        final List<String> texts;

        Part(Map<String, String> b) {
            name = b.get("name");
            files = need(b, "files");
            licence = need(b, "licence");
            holder = need(b, "holder");
            source = need(b, "source");
            changes = need(b, "changes");
            note = b.get("note");
            String t = b.get("texts");
            if (t == null) {
                throw new IllegalArgumentException(name + ": no texts line");
            }
            texts = t.isEmpty() ? Collections.<String>emptyList() : Collections.unmodifiableList(Arrays.asList(t.split(" +")));
            if (texts.isEmpty() != !declared()) {
                throw new IllegalArgumentException(name + ": a declared licence names its texts, an undeclared one none");
            }
        }

        boolean declared() {
            return !UNDECLARED.equals(licence);
        }

        private static String need(Map<String, String> b, String k) {
            String v = b.get(k);
            if (v == null || v.isEmpty()) {
                throw new IllegalArgumentException(b.get("name") + ": no " + k);
            }
            return v;
        }
    }

    /** The header: kit, and in a build's copy version, commit, qnn; source and note. */
    final Map<String, String> kit;
    final List<Part> parts;
    /** Each licence text's file name in FOLDER and its sha256. */
    final Map<String, String> texts;

    private Licences(Map<String, String> kit, List<Part> parts, Map<String, String> texts) {
        this.kit = Collections.unmodifiableMap(kit);
        this.parts = Collections.unmodifiableList(parts);
        this.texts = Collections.unmodifiableMap(texts);
    }

    static Licences parse(String text) {
        List<Map<String, String>> blocks = new ArrayList<>();
        Map<String, String> block = null;
        String key = null;
        int n = 0;
        for (String line : text.split("\n", -1)) {
            n++;
            if (line.startsWith("#")) {
                continue;
            }
            if (line.trim().isEmpty()) {
                block = null;
                key = null;
                continue;
            }
            if (line.startsWith("  ")) {
                if (key == null) {
                    throw new IllegalArgumentException("line " + n + ": a continuation with no value before it");
                }
                block.put(key, (block.get(key) + " " + line.trim()).trim());
                continue;
            }
            int c = line.indexOf(':');
            String k = c > 0 ? line.substring(0, c) : "";
            if (!k.matches("[a-z0-9-]+")) {
                throw new IllegalArgumentException("line " + n + ": not \"key: value\"");
            }
            if (block == null) {
                block = new LinkedHashMap<>();
                blocks.add(block);
            }
            if (block.containsKey(k)) {
                throw new IllegalArgumentException("line " + n + ": " + k + " twice in one block");
            }
            block.put(k, line.substring(c + 1).trim());
            key = k;
        }
        if (blocks.isEmpty() || !blocks.get(0).containsKey("kit")) {
            throw new IllegalArgumentException("the list does not start with the kit");
        }
        Map<String, String> texts = new LinkedHashMap<>();
        List<Part> parts = new ArrayList<>();
        for (Map<String, String> b : blocks.subList(1, blocks.size())) {
            String first = b.keySet().iterator().next();
            if (first.equals("text")) {
                String sha = b.get("sha256");
                if (sha == null || !sha.matches("[0-9a-f]{64}") || texts.put(b.get("text"), sha) != null) {
                    throw new IllegalArgumentException("text " + b.get("text") + ": no sha256, or named twice");
                }
            } else if (first.equals("name")) {
                parts.add(new Part(b));
            } else {
                throw new IllegalArgumentException("a block starting with " + first);
            }
        }
        for (Part p : parts) {
            for (String t : p.texts) {
                if (!texts.containsKey(t)) {
                    throw new IllegalArgumentException(p.name + ": text " + t + " is not in the list");
                }
            }
        }
        return new Licences(blocks.get(0), parts, texts);
    }
}
