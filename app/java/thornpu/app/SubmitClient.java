package thornpu.app;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * HTTPS-only client for the Thor NPU Kit anonymous report intake worker (intake/src/worker.js).
 * Uses only java.net.HttpURLConnection (zero external dependencies) and enforces https:// strictly.
 * Response parsing and challenge validation are plain Java so PC unit tests exercise them directly.
 */
final class SubmitClient {
    static final int MAX_POW_BITS = 22;   // refuses hostile/misconfigured challenges that would stall the device CPU
    private static final int CONNECT_TIMEOUT_MS = 15_000;
    private static final int READ_TIMEOUT_MS = 20_000;
    private static final int MAX_RESPONSE_BYTES = 16_384;

    private static final Pattern JSON_STR = Pattern.compile("\"([A-Za-z0-9_]+)\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
    private static final Pattern JSON_INT = Pattern.compile("\"([A-Za-z0-9_]+)\"\\s*:\\s*(\\d{1,9})");

    private SubmitClient() {}

    static final class Challenge {
        final String token;
        final int powBits;

        Challenge(String token, int powBits) {
            this.token = token;
            this.powBits = powBits;
        }
    }

    static final class Outcome {
        static final int CREATED = 0, UPDATED = 1, DUPLICATE = 2, LIMIT = 3, RATE_LIMITED = 4, ERROR = 5;
        final int kind;
        final int httpStatus;
        final String message;

        Outcome(int kind, int httpStatus, String message) {
            this.kind = kind;
            this.httpStatus = httpStatus;
            this.message = message;
        }

        boolean accepted() {
            return kind == CREATED || kind == UPDATED;
        }
    }

    static boolean isHttpsEndpoint(String url) {
        if (url == null) {
            return false;
        }
        String t = url.trim();
        return t.startsWith("https://") && t.length() > 10 && !t.contains(" ") && !t.contains("\n") && !t.contains("\r");
    }

    /** Executes the 2-step challenge -> PoW -> POST /v1/submit flow synchronously (call on a background thread). */
    static Outcome submit(String baseUrl, String userAgent, String clientDedupKey, Submission.Bundle bundle) {
        if (!isHttpsEndpoint(baseUrl)) {
            return new Outcome(Outcome.ERROR, 0, "Online submission endpoint is not configured in this build.");
        }
        String root = baseUrl.trim();
        while (root.endsWith("/")) {
            root = root.substring(0, root.length() - 1);
        }
        try {
            HttpResult chRes = http("GET", root + "/v1/challenge", userAgent, null);
            if (chRes.status != 200) {
                return new Outcome(Outcome.ERROR, chRes.status, "Could not start submission (HTTP " + chRes.status + ").");
            }
            Challenge ch = parseChallenge(chRes.body);
            if (ch == null) {
                return new Outcome(Outcome.ERROR, chRes.status, "Unexpected challenge response from the intake server.");
            }
            String nonce = Submission.solvePow(ch.token, ch.powBits);
            String payload = Submission.envelopeJson(ch.token, nonce, clientDedupKey, bundle);
            HttpResult subRes = http("POST", root + "/v1/submit", userAgent, payload);
            return parseOutcome(subRes.status, subRes.body);
        } catch (IOException e) {
            String msg = e.getMessage();
            return new Outcome(Outcome.ERROR, 0, "Network error: " + (msg == null || msg.isEmpty() ? e.getClass().getSimpleName() : msg));
        } catch (RuntimeException e) {
            return new Outcome(Outcome.ERROR, 0, "Submission failed: " + (e.getMessage() != null ? e.getMessage() : e.toString()));
        }
    }

    static Challenge parseChallenge(String body) {
        if (body == null || body.isEmpty()) {
            return null;
        }
        String token = extractString(body, "challenge_token");
        int bits = extractInt(body, "pow_bits", -1);
        if (token == null || !token.matches("^v1\\.\\d{1,12}\\.[0-9a-f]{24}\\.[0-9a-f]{32}$") || bits < 0 || bits > MAX_POW_BITS) {
            return null;
        }
        return new Challenge(token, bits);
    }

    static Outcome parseOutcome(int status, String body) {
        String st = extractString(body, "status");
        String action = extractString(body, "action");
        String msg = extractString(body, "message");
        if (status == 201 || (status == 200 && "created".equals(action))) {
            return new Outcome(Outcome.CREATED, status,
                    "Submitted anonymously. Your summary is queued for validation before joining the public CC0 dataset.");
        }
        if (status == 200 && ("updated".equals(action) || "accepted".equals(st))) {
            return new Outcome(Outcome.UPDATED, status,
                    "Submission updated. Your new benchmark results replaced this device's earlier entry for this firmware.");
        }
        if (status == 409 && "duplicate".equals(st)) {
            return new Outcome(Outcome.DUPLICATE, status, msg != null ? msg
                    : "Already submitted for this device and firmware. Run additional benchmarks to update your entry.");
        }
        if (status == 409 && "limit_reached".equals(st)) {
            return new Outcome(Outcome.LIMIT, status, msg != null ? msg : "Submission update limit reached for this device.");
        }
        if (status == 429 || "rate_limited".equals(st)) {
            return new Outcome(Outcome.RATE_LIMITED, status, msg != null ? msg : "Too many submissions from this connection today. Try again tomorrow.");
        }
        return new Outcome(Outcome.ERROR, status, msg != null ? msg : "Server returned HTTP " + status + ".");
    }

    /** Semver major.minor.patch comparison used for client-side repeat/update gating. */
    static int compareSemver(String a, String b) {
        int[] pa = parseSemver(a), pb = parseSemver(b);
        for (int i = 0; i < 3; i++) {
            if (pa[i] != pb[i]) {
                return Integer.compare(pa[i], pb[i]);
            }
        }
        return 0;
    }

    private static int[] parseSemver(String s) {
        int[] out = {0, 0, 0};
        if (s == null) {
            return out;
        }
        String core = s.split("-", 2)[0];
        String[] parts = core.split("\\.");
        for (int i = 0; i < Math.min(3, parts.length); i++) {
            try {
                out[i] = Integer.parseInt(parts[i]);
            } catch (NumberFormatException ignored) {
                out[i] = 0;
            }
        }
        return out;
    }

    private static String extractString(String json, String key) {
        if (json == null) {
            return null;
        }
        Matcher m = JSON_STR.matcher(json);
        while (m.find()) {
            if (key.equals(m.group(1))) {
                return unescape(m.group(2));
            }
        }
        return null;
    }

    private static int extractInt(String json, String key, int fallback) {
        if (json == null) {
            return fallback;
        }
        Matcher m = JSON_INT.matcher(json);
        while (m.find()) {
            if (key.equals(m.group(1))) {
                try {
                    return Integer.parseInt(m.group(2));
                } catch (NumberFormatException ignored) {
                    return fallback;
                }
            }
        }
        return fallback;
    }

    private static String unescape(String s) {
        StringBuilder b = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == '\\' && i + 1 < s.length()) {
                char n = s.charAt(++i);
                switch (n) {
                    case '"': b.append('"'); break;
                    case '\\': b.append('\\'); break;
                    case '/': b.append('/'); break;
                    case 'n': b.append('\n'); break;
                    case 'r': b.append('\r'); break;
                    case 't': b.append('\t'); break;
                    default: b.append(n); break;
                }
            } else {
                b.append(c);
            }
        }
        return b.toString();
    }

    private static final class HttpResult {
        final int status;
        final String body;

        HttpResult(int status, String body) {
            this.status = status;
            this.body = body;
        }
    }

    private static HttpResult http(String method, String urlStr, String userAgent, String jsonBody) throws IOException {
        if (!isHttpsEndpoint(urlStr)) {
            throw new IOException("Refusing non-HTTPS URL");
        }
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        conn.setInstanceFollowRedirects(false);
        conn.setUseCaches(false);
        conn.setConnectTimeout(CONNECT_TIMEOUT_MS);
        conn.setReadTimeout(READ_TIMEOUT_MS);
        conn.setRequestMethod(method);
        conn.setRequestProperty("Accept", "application/json");
        conn.setRequestProperty("User-Agent", userAgent);
        try {
            if (jsonBody != null) {
                byte[] bytes = jsonBody.getBytes(StandardCharsets.UTF_8);
                conn.setDoOutput(true);
                conn.setFixedLengthStreamingMode(bytes.length);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                try (OutputStream out = conn.getOutputStream()) {
                    out.write(bytes);
                }
            }
            int code = conn.getResponseCode();
            InputStream in = code >= 200 && code < 400 ? conn.getInputStream() : conn.getErrorStream();
            String body = in == null ? "" : readLimited(in);
            return new HttpResult(code, body);
        } finally {
            conn.disconnect();
        }
    }

    private static String readLimited(InputStream in) throws IOException {
        try (InputStream s = in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n, total = 0;
            while ((n = s.read(buf)) > 0 && total < MAX_RESPONSE_BYTES) {
                int take = Math.min(n, MAX_RESPONSE_BYTES - total);
                out.write(buf, 0, take);
                total += take;
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
