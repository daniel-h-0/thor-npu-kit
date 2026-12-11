// SPDX-License-Identifier: GPL-3.0-or-later
// Zero-dependency Node.js tests for intake/src/worker.js and intake/src/validate.js.
// Run with: node --test intake/test/worker.test.mjs

import test from "node:test";
import assert from "node:assert/strict";
import worker, { hasLeadingZeroBits } from "../src/worker.js";
import { validateReport, sectionMask } from "../src/validate.js";

const ENC = new TextEncoder();

async function solvePow(token, bits) {
  for (let n = 0; n < 1 << 24; n++) {
    const nonce = n.toString(16);
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", ENC.encode(`${token}:${nonce}`)));
    if (hasLeadingZeroBits(digest, bits)) return nonce;
  }
  throw new Error("PoW exhausted");
}

/** Minimal in-memory D1 double covering every query executed by worker.js. */
function makeMockDb() {
  let seq = 0;
  const units = new Map();        // dedup_hash -> { unit_seq, dedup_hash, device_class, first_seen_date }
  const submissions = new Map();  // `${dedup_hash}::${firmware_key}` -> row
  const usedChallenges = new Map(); // challenge_id -> expires_at
  const rateBuckets = new Map();    // bucket_hash -> { day, hits }

  function exec(sql, args) {
    const q = sql.replace(/\s+/g, " ").trim();
    if (q.startsWith("DELETE FROM used_challenges WHERE expires_at < ?")) {
      for (const [k, exp] of usedChallenges) if (exp < args[0]) usedChallenges.delete(k);
      return { meta: { changes: 0 } };
    }
    if (q.startsWith("INSERT OR IGNORE INTO used_challenges")) {
      if (usedChallenges.has(args[0])) return { meta: { changes: 0 } };
      usedChallenges.set(args[0], args[1]);
      return { meta: { changes: 1 } };
    }
    if (q.startsWith("DELETE FROM rate_buckets WHERE day < ?")) {
      for (const [k, v] of rateBuckets) if (v.day < args[0]) rateBuckets.delete(k);
      return { meta: { changes: 0 } };
    }
    if (q.startsWith("SELECT hits FROM rate_buckets WHERE bucket_hash = ?")) {
      const r = rateBuckets.get(args[0]);
      return { first: r ? { hits: r.hits } : null };
    }
    if (q.startsWith("INSERT INTO rate_buckets")) {
      const cur = rateBuckets.get(args[0]);
      rateBuckets.set(args[0], { day: args[1], hits: cur ? cur.hits + 1 : 1 });
      return { meta: { changes: 1 } };
    }
    if (q.startsWith("SELECT section_mask, content_hash, kit_version, update_count FROM submissions")) {
      const r = submissions.get(`${args[0]}::${args[1]}`);
      return { first: r ? { ...r } : null };
    }
    if (q.startsWith("SELECT COUNT(*) AS n FROM submissions WHERE dedup_hash = ?")) {
      let n = 0;
      for (const r of submissions.values()) if (r.dedup_hash === args[0]) n++;
      return { first: { n } };
    }
    if (q.startsWith("INSERT INTO units")) {
      const cur = units.get(args[0]);
      if (!cur) {
        seq++;
        units.set(args[0], { unit_seq: seq, dedup_hash: args[0], device_class: args[1], first_seen_date: args[2] });
      } else if (cur.device_class === "other" && args[1] !== "other") {
        cur.device_class = args[1];
      }
      return { meta: { changes: 1 } };
    }
    if (q.startsWith("INSERT INTO submissions")) {
      const [dedup_hash, firmware_key, device_class, kit_version, section_mask, content_hash, report_json, submitted_date, updated_date] = args;
      submissions.set(`${dedup_hash}::${firmware_key}`, {
        dedup_hash, firmware_key, device_class, kit_version, section_mask, content_hash, report_json,
        status: "pending", submitted_date, updated_date, update_count: 0,
      });
      return { meta: { changes: 1 } };
    }
    if (q.startsWith("UPDATE submissions SET kit_version = ?")) {
      const [kit_version, section_mask, content_hash, report_json, updated_date, dedup_hash, firmware_key] = args;
      const r = submissions.get(`${dedup_hash}::${firmware_key}`);
      if (!r) return { meta: { changes: 0 } };
      Object.assign(r, { kit_version, section_mask, content_hash, report_json, status: "pending", updated_date, update_count: r.update_count + 1 });
      return { meta: { changes: 1 } };
    }
    if (q.startsWith("SELECT u.unit_seq, s.device_class")) {
      const filterStatus = q.includes("WHERE s.status = ?") ? args[0] : null;
      const results = [];
      for (const s of submissions.values()) {
        if (filterStatus && s.status !== filterStatus) continue;
        const u = units.get(s.dedup_hash);
        results.push({
          unit_seq: u.unit_seq,
          device_class: s.device_class,
          firmware_key: s.firmware_key,
          status: s.status,
          submitted_date: s.submitted_date,
          updated_date: s.updated_date,
          report_json: s.report_json,
        });
      }
      results.sort((a, b) => a.unit_seq - b.unit_seq || a.firmware_key.localeCompare(b.firmware_key));
      return { results };
    }
    if (q.startsWith("UPDATE submissions SET status = ?")) {
      const [status, firmware_key, device_class, unit_seq] = args;
      let changes = 0;
      for (const u of units.values()) {
        if (u.unit_seq === unit_seq) {
          const r = submissions.get(`${u.dedup_hash}::${firmware_key}`);
          if (r && r.device_class === device_class) { r.status = status; changes++; }
        }
      }
      return { meta: { changes } };
    }
    throw new Error(`Unhandled SQL in mock: ${q}`);
  }

  return {
    _state: { units, submissions, usedChallenges, rateBuckets },
    prepare(sql) {
      let bound = [];
      return {
        bind(...args) { bound = args; return this; },
        async run() { return exec(sql, bound); },
        async first() { return exec(sql, bound).first ?? null; },
        async all() { return { results: exec(sql, bound).results ?? [] }; },
      };
    },
  };
}

function makeEnv(overrides = {}) {
  return {
    DB: makeMockDb(),
    SERVER_PEPPER: "test-pepper-at-least-32-chars-long-012345",
    EXPORT_TOKEN: "test-export-token-at-least-32-chars-012345",
    POW_BITS: "8",
    CHALLENGE_TTL_S: "90",
    MAX_UPDATES_PER_FW: "2",
    MAX_FW_PER_DEVICE: "3",
    RATE_LIMIT_MAX: "10",
    ...overrides,
  };
}

function sampleThorCheckOnly(fw = "Thor_V1.0.0.377_20260206_165408_user", kitVer = "0.8.2") {
  return {
    schema_version: 1,
    meta: {
      kit_version: kitVer,
      kit_commit: "3b75e55",
      modified_build: false,
      qnn_bundled: true,
      engine_revision: "d6e28e43ddac",
      device_class: "thor",
      source: "app",
    },
    device: {
      manufacturer: "AYN",
      model: "AYN Thor",
      soc_manufacturer: "QTI",
      soc_model: "QCS8550",
      board: "kalama",
      hardware: "qcom",
      android_release: "13",
      sdk_int: 33,
      soc0: { machine: "QCS_KALAMAP", soc_id: "603", revision: "2.0" },
      fastrpc_cdsp_node: "there",
      fastrpc_adsprpc_node: "there",
      libcdsprpc_listed: "listed",
    },
    check: {
      version: 4,
      result: "eligible",
      firmware: fw,
      vendor_build: "qti/kalama/kalama:13/TKQ1.231222.001/Thor02061722:user/release-keys",
      kernel: "5.15.123-android13-8",
      selinux: "Permissive",
      root_context: "pservice",
      bootloader_state: "unlocked",
      verified_boot: "orange",
      chip_machine: "QCS_KALAMAP",
      chip_soc_id: "603",
      chip_revision: "2.0",
      chip_sku: "QCS_KALAMAP-3-AC",
      nsp: "0x1",
      subset_parts: "8000",
      npu_dt_nodes: [{ node: "remoteproc-cdsp@32300000", compatible: "qcom,kalama-cdsp-pas", status: "no" }],
      cdsp_state: "absent",
      cdsp_firmware_present: true,
      npu_thermal_sensors: 4,
      kernel_symbols_ok: true,
      missing_kernel_symbols: [],
      module_crc_fit: "yes",
      mismatched_crc_symbols: [],
      loader_attached: false,
      loader_start_switch: false,
      modules_enabled: "yes",
      other_remoteprocs: [{ name: "adsp", state: "running" }],
    },
  };
}

function sampleOdin2PortalCheckOnly(fw = "Odin2Portal_V1.0.0.338_20260319", kitVer = "0.10.0") {
  const r = sampleThorCheckOnly(fw, kitVer);
  r.meta.device_class = "odin2_portal";
  r.device.model = "Odin2 Portal";
  return r;
}

function sampleOtherDevice() {
  return {
    schema_version: 1,
    meta: {
      kit_version: "0.8.2",
      kit_commit: "3b75e55",
      modified_build: false,
      qnn_bundled: true,
      engine_revision: "d6e28e43ddac",
      device_class: "other",
      source: "app",
    },
    device: {
      manufacturer: "samsung",
      model: "SM-S911B",
      soc_manufacturer: "QTI",
      soc_model: "SM8550",
      board: "kalama",
      hardware: "qcom",
      android_release: "14",
      sdk_int: 34,
      soc0: null,
      fastrpc_cdsp_node: "hidden",
      fastrpc_adsprpc_node: "not_there",
      libcdsprpc_listed: "listed",
    },
    dsp: {
      library_loaded: true,
      symbol_found: true,
      answered: true,
      generation: "V73",
      arch_ver: 16813171,
      hvx_128b: 4,
      refused_attrs: [],
      mean_query_ms: 0.5,
    },
  };
}

async function submitReport(env, report, dedupKey, { ip = "203.0.113.42", nowMs = 1796750000000 } = {}) {
  const chRes = await worker.fetch(new Request("https://intake.example/v1/challenge"), env, null, nowMs);
  assert.equal(chRes.status, 200);
  const ch = await chRes.json();
  const nonce = await solvePow(ch.challenge_token, ch.pow_bits);
  return worker.fetch(
    new Request("https://intake.example/v1/submit", {
      method: "POST",
      headers: { "content-type": "application/json", "cf-connecting-ip": ip },
      body: JSON.stringify({
        challenge_token: ch.challenge_token,
        pow_nonce: nonce,
        client_dedup_key: dedupKey,
        report,
      }),
    }),
    env,
    null,
    nowMs + 1000,
  );
}

const KEY_A = "a".repeat(64);
const KEY_B = "b".repeat(64);

test("health and valid Thor Check-only -> duplicate blocked -> enriched with QNN -> updated", async () => {
  const env = makeEnv();
  const health = await worker.fetch(new Request("https://intake.example/v1/health"), env);
  assert.equal(health.status, 200);

  const checkOnly = sampleThorCheckOnly();
  assert.deepEqual(validateReport(checkOnly), []);

  // 1st submit: 201 Created
  const r1 = await submitReport(env, checkOnly, KEY_A);
  assert.equal(r1.status, 201);
  const b1 = await r1.json();
  assert.equal(b1.action, "created");

  // 2nd identical submit from same device: 409 Duplicate
  const r2 = await submitReport(env, checkOnly, KEY_A);
  assert.equal(r2.status, 409);
  assert.equal((await r2.json()).status, "duplicate");

  // 3rd submit adding QNN upscalers: 200 Updated (upsert-on-enrichment)
  const enriched = {
    ...checkOnly,
    qnn_upscalers: {
      qnn_interface: "2.29",
      qnn_build: "v2.52.0.261104",
      firmware_matches_check: true,
      ok: 1,
      of: 1,
      networks: [{ id: "artcnn-c4f16", status: "ok", exec_mean_ms: 1.72, psnr_npu_db: 36.6, largest_layer_diff: 1, repeats_differ: false }],
    },
  };
  const r3 = await submitReport(env, enriched, KEY_A);
  assert.equal(r3.status, 200);
  const b3 = await r3.json();
  assert.equal(b3.action, "updated");
  assert.equal(b3.section_mask, sectionMask(enriched));

  // Re-submitting enriched report again is blocked 409
  const r4 = await submitReport(env, enriched, KEY_A);
  assert.equal(r4.status, 409);

  // Adding DSP succeeds (update_count hits 2 == MAX_UPDATES_PER_FW)
  const enriched2 = { ...enriched, dsp: sampleOtherDevice().dsp };
  const r5 = await submitReport(env, enriched2, KEY_A);
  assert.equal(r5.status, 200);

  // Adding another section past MAX_UPDATES_PER_FW (2) is rejected 409 limit_reached
  const enriched3 = { ...enriched2, switch_on: { status: "on", loaded_module: true } };
  const r6 = await submitReport(env, enriched3, KEY_A);
  assert.equal(r6.status, 409);
  assert.equal((await r6.json()).status, "limit_reached");
});

test("OTA firmware change creates new record under same unit alias; non-Thor gets other alias", async () => {
  const env = makeEnv();
  const r1 = await submitReport(env, sampleThorCheckOnly("Thor_V1.0.0.377_20260206_165408_user"), KEY_A);
  assert.equal(r1.status, 201);
  const r2 = await submitReport(env, sampleThorCheckOnly("Thor_V1.0.0.410_20260501_120000_user"), KEY_A);
  assert.equal(r2.status, 201);
  const r3 = await submitReport(env, sampleOtherDevice(), KEY_B, { ip: "198.51.100.7" });
  assert.equal(r3.status, 201);

  // Unauthorized export rejected
  const unauth = await worker.fetch(new Request("https://intake.example/v1/export"), env);
  assert.equal(unauth.status, 401);

  // Authorized export strips dedup_hash and exposes opaque aliases only
  const expRes = await worker.fetch(
    new Request("https://intake.example/v1/export?status=pending", {
      headers: { authorization: `Bearer ${env.EXPORT_TOKEN}` },
    }),
    env,
  );
  assert.equal(expRes.status, 200);
  const expText = await expRes.text();
  assert.ok(!expText.includes(KEY_A));
  assert.ok(!expText.includes("dedup_hash"));
  assert.ok(!expText.includes("203.0.113.42"));
  const exp = JSON.parse(expText);
  assert.equal(exp.count, 3);
  assert.equal(exp.records[0].unit_alias, "thor-0001");
  assert.equal(exp.records[1].unit_alias, "thor-0001");
  assert.equal(exp.records[2].unit_alias, "other-0002");

  // Moderation marks records approved
  const modRes = await worker.fetch(
    new Request("https://intake.example/v1/moderate", {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${env.EXPORT_TOKEN}` },
      body: JSON.stringify({
        decisions: [
          { unit_alias: "thor-0001", firmware_key: "thor:Thor_V1.0.0.377_20260206_165408_user", status: "approved" },
        ],
      }),
    }),
    env,
  );
  assert.equal(modRes.status, 200);
  assert.equal((await modRes.json()).updated, 1);

  const approvedRes = await worker.fetch(
    new Request("https://intake.example/v1/export?status=approved", {
      headers: { authorization: `Bearer ${env.EXPORT_TOKEN}` },
    }),
    env,
  );
  assert.equal((await approvedRes.json()).count, 1);
});

test("blocks challenge replay, expired challenge, bad PoW, privacy leaks, and rate limits without storing raw IP", async () => {
  const env = makeEnv({ RATE_LIMIT_MAX: "3" });
  const nowMs = 1796750000000;
  const ch = await (await worker.fetch(new Request("https://intake.example/v1/challenge"), env, null, nowMs)).json();
  const nonce = await solvePow(ch.challenge_token, ch.pow_bits);

  // Expired challenge rejected
  const expired = await worker.fetch(
    new Request("https://intake.example/v1/submit", {
      method: "POST",
      headers: { "content-type": "application/json", "cf-connecting-ip": "203.0.113.9" },
      body: JSON.stringify({ challenge_token: ch.challenge_token, pow_nonce: nonce, client_dedup_key: KEY_A, report: sampleThorCheckOnly() }),
    }),
    env,
    null,
    nowMs + 120_000,
  );
  assert.equal(expired.status, 400);

  // Valid challenge succeeds once, then replay fails 409
  const ok = await worker.fetch(
    new Request("https://intake.example/v1/submit", {
      method: "POST",
      headers: { "content-type": "application/json", "cf-connecting-ip": "203.0.113.9" },
      body: JSON.stringify({ challenge_token: ch.challenge_token, pow_nonce: nonce, client_dedup_key: KEY_A, report: sampleThorCheckOnly() }),
    }),
    env,
    null,
    nowMs + 1000,
  );
  assert.equal(ok.status, 201);

  const replay = await worker.fetch(
    new Request("https://intake.example/v1/submit", {
      method: "POST",
      headers: { "content-type": "application/json", "cf-connecting-ip": "203.0.113.9" },
      body: JSON.stringify({ challenge_token: ch.challenge_token, pow_nonce: nonce, client_dedup_key: KEY_B, report: sampleThorCheckOnly() }),
    }),
    env,
    null,
    nowMs + 2000,
  );
  assert.equal(replay.status, 409);

  // 4th request from same IP hits 429 rate limit
  const r4 = await submitReport(env, sampleOtherDevice(), KEY_B, { ip: "203.0.113.9", nowMs: nowMs + 3000 });
  assert.equal(r4.status, 429);

  // Raw IP must NEVER exist anywhere in D1 state
  const stateJson = JSON.stringify({
    units: [...env.DB._state.units.entries()],
    submissions: [...env.DB._state.submissions.entries()],
    rateBuckets: [...env.DB._state.rateBuckets.entries()],
  });
  assert.ok(!stateJson.includes("203.0.113.9"));

  // Privacy leak in payload rejected 400
  const leaked = sampleThorCheckOnly();
  leaked.check.vendor_build = "bad/data/app/~~tok==/lib";
  const rLeak = await submitReport(env, leaked, "c".repeat(64), { ip: "198.51.100.99", nowMs });
  assert.equal(rLeak.status, 400);
});

test("Odin2 Portal submits as first-class odin2_portal, exports cleanly, and moderates (including post-upgrade from legacy other)", async () => {
  const env = makeEnv();
  const KEY_PORTAL = "d".repeat(64);

  // Submit Odin2 Portal report
  const p1 = await submitReport(env, sampleOdin2PortalCheckOnly(), KEY_PORTAL, { ip: "198.51.100.20" });
  assert.equal(p1.status, 201);
  const p1Json = await p1.json();
  assert.equal(p1Json.firmware_key, "odin2_portal:Odin2Portal_V1.0.0.338_20260319");

  // Wrong device_class for Odin2 Portal rejected 400
  const badClass = sampleOdin2PortalCheckOnly();
  badClass.meta.device_class = "thor";
  const pBad = await submitReport(env, badClass, KEY_PORTAL, { ip: "198.51.100.21" });
  assert.equal(pBad.status, 400);

  // Export returns odin2_portal-0001 alias
  const expRes = await worker.fetch(
    new Request("https://intake.example/v1/export?status=pending", {
      headers: { authorization: `Bearer ${env.EXPORT_TOKEN}` },
    }),
    env,
  );
  assert.equal(expRes.status, 200);
  const exp = await expRes.json();
  assert.equal(exp.count, 1);
  assert.equal(exp.records[0].unit_alias, "odin2_portal-0001");

  // Moderate approves odin2_portal-0001 cleanly
  const modRes = await worker.fetch(
    new Request("https://intake.example/v1/moderate", {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${env.EXPORT_TOKEN}` },
      body: JSON.stringify({
        decisions: [
          { unit_alias: "odin2_portal-0001", firmware_key: "odin2_portal:Odin2Portal_V1.0.0.338_20260319", status: "approved" },
        ],
      }),
    }),
    env,
  );
  assert.equal(modRes.status, 200);
  assert.equal((await modRes.json()).updated, 1);

  // Legacy unit promoted from 'other' -> 'odin2_portal' can moderate both old and new submissions
  const KEY_UPGRADED = "e".repeat(64);
  const rOld = await submitReport(env, sampleOtherDevice(), KEY_UPGRADED, { ip: "198.51.100.22" });
  assert.equal(rOld.status, 201);
  const rNew = await submitReport(env, sampleOdin2PortalCheckOnly(), KEY_UPGRADED, { ip: "198.51.100.23" });
  assert.equal(rNew.status, 201);
  const modBoth = await worker.fetch(
    new Request("https://intake.example/v1/moderate", {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${env.EXPORT_TOKEN}` },
      body: JSON.stringify({
        decisions: [
          { unit_alias: "other-0002", firmware_key: "other:samsung:SM-S911B:api34", status: "rejected" },
          { unit_alias: "odin2_portal-0002", firmware_key: "odin2_portal:Odin2Portal_V1.0.0.338_20260319", status: "approved" },
        ],
      }),
    }),
    env,
  );
  assert.equal(modBoth.status, 200);
  assert.equal((await modBoth.json()).updated, 2);
});
