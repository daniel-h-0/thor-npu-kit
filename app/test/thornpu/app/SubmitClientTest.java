package thornpu.app;

/**
 * Plain-Java tests for SubmitClient's HTTPS enforcement, challenge parsing, PoW difficulty bounds,
 * response classification, and semver comparison.
 *   java thornpu.app.SubmitClientTest
 */
public final class SubmitClientTest {
    private static int failed;

    private static void check(boolean ok, String what) {
        if (!ok) {
            failed++;
            System.out.println("FAILED: " + what);
        }
    }

    public static void main(String[] a) {
        // HTTPS enforcement
        check(SubmitClient.isHttpsEndpoint("https://thor-npu-intake.example.workers.dev"), "https accepted");
        check(!SubmitClient.isHttpsEndpoint("http://thor-npu-intake.example.workers.dev"), "http rejected");
        check(!SubmitClient.isHttpsEndpoint(""), "empty rejected");
        check(!SubmitClient.isHttpsEndpoint(null), "null rejected");
        check(!SubmitClient.isHttpsEndpoint("https://bad host/x"), "space rejected");

        // Challenge parsing & hostile PoW difficulty clamp
        String tok = "v1.1796750090." + "0123456789abcdef01234567" + "." + "abcdef0123456789abcdef0123456789";
        SubmitClient.Challenge ch = SubmitClient.parseChallenge("{\"challenge_token\":\"" + tok + "\",\"pow_bits\":16,\"expires_in_s\":90}");
        check(ch != null && tok.equals(ch.token) && ch.powBits == 16, "valid challenge parsed");
        check(SubmitClient.parseChallenge("{\"challenge_token\":\"" + tok + "\",\"pow_bits\":28}") == null, "excessive pow_bits rejected");
        check(SubmitClient.parseChallenge("{\"challenge_token\":\"bad\",\"pow_bits\":16}") == null, "bad token rejected");

        // Outcome classification
        SubmitClient.Outcome created = SubmitClient.parseOutcome(201, "{\"status\":\"accepted\",\"action\":\"created\"}");
        check(created.kind == SubmitClient.Outcome.CREATED && created.accepted(), "201 created");

        SubmitClient.Outcome updated = SubmitClient.parseOutcome(200, "{\"status\":\"accepted\",\"action\":\"updated\"}");
        check(updated.kind == SubmitClient.Outcome.UPDATED && updated.accepted(), "200 updated");

        SubmitClient.Outcome dup = SubmitClient.parseOutcome(409, "{\"status\":\"duplicate\",\"message\":\"Already sent\"}");
        check(dup.kind == SubmitClient.Outcome.DUPLICATE && !dup.accepted() && "Already sent".equals(dup.message), "409 duplicate");

        SubmitClient.Outcome lim = SubmitClient.parseOutcome(409, "{\"status\":\"limit_reached\",\"message\":\"Cap hit\"}");
        check(lim.kind == SubmitClient.Outcome.LIMIT && !lim.accepted() && "Cap hit".equals(lim.message), "409 limit");

        SubmitClient.Outcome rl = SubmitClient.parseOutcome(429, "{\"status\":\"rate_limited\",\"message\":\"Slow down\"}");
        check(rl.kind == SubmitClient.Outcome.RATE_LIMITED && !rl.accepted() && "Slow down".equals(rl.message), "429 rate limited");

        SubmitClient.Outcome err = SubmitClient.parseOutcome(500, "{\"status\":\"error\",\"message\":\"Server down\"}");
        check(err.kind == SubmitClient.Outcome.ERROR && !err.accepted() && "Server down".equals(err.message), "500 error");

        // Semver comparison
        check(SubmitClient.compareSemver("0.9.0", "0.8.2") > 0, "0.9.0 > 0.8.2");
        check(SubmitClient.compareSemver("0.8.2", "0.8.2") == 0, "0.8.2 == 0.8.2");
        check(SubmitClient.compareSemver("0.8.2", "0.9.0") < 0, "0.8.2 < 0.9.0");
        check(SubmitClient.compareSemver("0.8.3-rc1", "0.8.2") > 0, "0.8.3-rc1 > 0.8.2");

        if (failed > 0) {
            System.out.println("SubmitClientTest: " + failed + " failed");
            System.exit(1);
        }
        System.out.println("SubmitClientTest: all checks passed");
    }
}
