// SPDX-License-Identifier: GPL-3.0-or-later
// Thor NPU Kit anonymous hardware-report intake worker (Cloudflare Workers + D1).
//
// Privacy invariants:
//   - Raw client IPs are NEVER written to D1 or returned by any endpoint (only daily salted HMAC buckets, pruned daily).
//   - Raw ANDROID_ID is never sent by the app; the client SHA-256 key is HMAC-hashed with SERVER_PEPPER and NEVER exported.
//   - Timestamps in storage are coarsened to UTC day (YYYY-MM-DD).
//   - All submissions land in quarantine (status='pending') until reviewed/exported to the public CC0 dataset.

import {
  validateReport,
  sectionMask,
  firmwareKey,
  compareSemver,
  stableStringify,
  MAX_REPORT_BYTES,
} from "./validate.js";

const MAX_BODY_BYTES = MAX_REPORT_BYTES + 4096;
const ENC = new TextEncoder();

function json(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
      ...extraHeaders,
    },
  });
}

function toHex(buf) {
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function sha256Bytes(text) {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", ENC.encode(text)));
}

async function sha256Hex(text) {
  return toHex(await sha256Bytes(text));
}

async function hmacHex(secret, message) {
  const key = await crypto.subtle.importKey(
    "raw",
    ENC.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  return toHex(await crypto.subtle.sign("HMAC", key, ENC.encode(message)));
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const ba = ENC.encode(a);
  const bb = ENC.encode(b);
  if (ba.length !== bb.length) return false;
  let diff = 0;
  for (let i = 0; i < ba.length; i++) diff |= ba[i] ^ bb[i];
  return diff === 0;
}

export function hasLeadingZeroBits(bytes, bits) {
  const full = Math.floor(bits / 8);
  const rem = bits % 8;
  for (let i = 0; i < full; i++) {
    if (bytes[i] !== 0) return false;
  }
  if (rem > 0) {
    const mask = (0xff << (8 - rem)) & 0xff;
    if ((bytes[full] & mask) !== 0) return false;
  }
  return true;
}

function utcDay(nowMs) {
  return new Date(nowMs).toISOString().slice(0, 10);
}

function intEnv(env, key, fallback) {
  const n = parseInt(env?.[key], 10);
  return Number.isFinite(n) && n >= 0 ? n : fallback;
}

function unitAlias(deviceClass, unitSeq) {
  return `${deviceClass}-${String(unitSeq).padStart(4, "0")}`;
}

async function issueChallenge(env, nowMs) {
  const powBits = Math.min(24, Math.max(0, intEnv(env, "POW_BITS", 16)));
  const ttl = Math.min(300, Math.max(15, intEnv(env, "CHALLENGE_TTL_S", 90)));
  const exp = Math.floor(nowMs / 1000) + ttl;
  const rand = new Uint8Array(12);
  crypto.getRandomValues(rand);
  const id = toHex(rand);
  const body = `v1.${exp}.${id}`;
  const sig = (await hmacHex(env.SERVER_PEPPER, `challenge:${body}`)).slice(0, 32);
  return {
    challenge_token: `${body}.${sig}`,
    pow_bits: powBits,
    expires_in_s: ttl,
  };
}

async function verifyChallengeAndPow(env, token, nonce, nowMs) {
  if (typeof token !== "string" || typeof nonce !== "string" || !/^[0-9a-f]{1,16}$/.test(nonce)) {
    return { ok: false, status: 400, error: "invalid challenge or pow_nonce" };
  }
  const parts = token.split(".");
  if (parts.length !== 4 || parts[0] !== "v1") {
    return { ok: false, status: 400, error: "malformed challenge_token" };
  }
  const exp = parseInt(parts[1], 10);
  const id = parts[2];
  const sig = parts[3];
  if (!Number.isFinite(exp) || !/^[0-9a-f]{24}$/.test(id) || !/^[0-9a-f]{32}$/.test(sig)) {
    return { ok: false, status: 400, error: "malformed challenge_token" };
  }
  const expected = (await hmacHex(env.SERVER_PEPPER, `challenge:v1.${exp}.${id}`)).slice(0, 32);
  if (!timingSafeEqual(sig, expected)) {
    return { ok: false, status: 400, error: "invalid challenge signature" };
  }
  const nowSec = Math.floor(nowMs / 1000);
  if (exp < nowSec) {
    return { ok: false, status: 400, error: "challenge expired; request a new one" };
  }
  const powBits = Math.min(24, Math.max(0, intEnv(env, "POW_BITS", 16)));
  const digest = await sha256Bytes(`${token}:${nonce}`);
  if (!hasLeadingZeroBits(digest, powBits)) {
    return { ok: false, status: 400, error: "proof-of-work did not meet difficulty" };
  }

  // Atomic single-use replay protection + prune expired challenges.
  await env.DB.prepare("DELETE FROM used_challenges WHERE expires_at < ?").bind(nowSec).run();
  const inserted = await env.DB.prepare("INSERT OR IGNORE INTO used_challenges (challenge_id, expires_at) VALUES (?, ?)")
    .bind(id, exp)
    .run();
  if ((inserted?.meta?.changes ?? 0) === 0) {
    return { ok: false, status: 409, error: "challenge already used" };
  }
  return { ok: true };
}

async function checkRateLimit(request, env, nowMs) {
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  if (env.SUBMIT_LIMITER && typeof env.SUBMIT_LIMITER.limit === "function") {
    const res = await env.SUBMIT_LIMITER.limit({ key: ip });
    if (!res.success) return false;
  }
  const maxDaily = intEnv(env, "RATE_LIMIT_MAX", 5);
  if (maxDaily <= 0) return true;
  const day = utcDay(nowMs);
  // Prune previous UTC days' salted IP buckets so nothing persists past the current day.
  await env.DB.prepare("DELETE FROM rate_buckets WHERE day < ?").bind(day).run();
  const bucketHash = await hmacHex(env.SERVER_PEPPER, `ip:${day}:${ip}`);
  const row = await env.DB.prepare("SELECT hits FROM rate_buckets WHERE bucket_hash = ?").bind(bucketHash).first();
  if (row && row.hits >= maxDaily) {
    return false;
  }
  await env.DB.prepare(
    "INSERT INTO rate_buckets (bucket_hash, day, hits) VALUES (?, ?, 1) ON CONFLICT(bucket_hash) DO UPDATE SET hits = hits + 1",
  ).bind(bucketHash, day).run();
  return true;
}

async function handleSubmit(request, env, nowMs) {
  const ct = (request.headers.get("content-type") || "").toLowerCase();
  if (!ct.includes("application/json")) {
    return json({ status: "error", message: "Content-Type must be application/json" }, 415);
  }
  const raw = await request.text();
  if (ENC.encode(raw).byteLength > MAX_BODY_BYTES) {
    return json({ status: "error", message: "Payload too large" }, 413);
  }
  let body;
  try {
    body = JSON.parse(raw);
  } catch {
    return json({ status: "error", message: "Invalid JSON" }, 400);
  }
  if (!body || typeof body !== "object") {
    return json({ status: "error", message: "Expected JSON object" }, 400);
  }

  // Validate client_dedup_key & report before consuming rate limit? No: rate-limit first to prevent DoS.
  const allowed = await checkRateLimit(request, env, nowMs);
  if (!allowed) {
    return json({ status: "rate_limited", message: "Too many submissions from this connection today. Try again tomorrow." }, 429);
  }

  const pow = await verifyChallengeAndPow(env, body.challenge_token, body.pow_nonce, nowMs);
  if (!pow.ok) {
    return json({ status: "error", message: pow.error }, pow.status);
  }

  if (typeof body.client_dedup_key !== "string" || !/^[0-9a-f]{64}$/.test(body.client_dedup_key)) {
    return json({ status: "error", message: "client_dedup_key must be a 64-char hex SHA-256 digest" }, 400);
  }

  const errs = validateReport(body.report);
  if (errs.length > 0) {
    return json({ status: "invalid_report", message: "Report failed validation", errors: errs.slice(0, 10) }, 400);
  }

  const report = body.report;
  const deviceClass = report.meta.device_class;
  const fwKey = firmwareKey(report);
  const mask = sectionMask(report);
  const kitVersion = report.meta.kit_version;
  const canonical = stableStringify(report);
  const contentHash = await sha256Hex(canonical);
  const dedupHash = await hmacHex(env.SERVER_PEPPER, `dedup:v1:${body.client_dedup_key}`);
  const today = utcDay(nowMs);

  const existing = await env.DB.prepare(
    "SELECT section_mask, content_hash, kit_version, update_count FROM submissions WHERE dedup_hash = ? AND firmware_key = ?",
  ).bind(dedupHash, fwKey).first();

  if (!existing) {
    const maxFw = intEnv(env, "MAX_FW_PER_DEVICE", 6);
    const countRow = await env.DB.prepare("SELECT COUNT(*) AS n FROM submissions WHERE dedup_hash = ?").bind(dedupHash).first();
    if ((countRow?.n ?? 0) >= maxFw) {
      return json({ status: "limit_reached", message: "Firmware submission limit reached for this device." }, 409);
    }
    await env.DB.prepare(
      `INSERT INTO units (dedup_hash, device_class, first_seen_date) VALUES (?, ?, ?)
       ON CONFLICT(dedup_hash) DO UPDATE SET device_class = excluded.device_class
         WHERE units.device_class = 'other' AND excluded.device_class != 'other'`,
    ).bind(dedupHash, deviceClass, today).run();

    await env.DB.prepare(
      `INSERT INTO submissions
         (dedup_hash, firmware_key, device_class, kit_version, section_mask, content_hash, report_json, status, submitted_date, updated_date, update_count)
       VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, 0)`,
    ).bind(dedupHash, fwKey, deviceClass, kitVersion, mask, contentHash, canonical, today, today).run();

    return json({
      status: "accepted",
      action: "created",
      firmware_key: fwKey,
      section_mask: mask,
    }, 201);
  }

  // Upsert-on-enrichment: only accept if new measurement sections were added or a newer kit version produced different results.
  const addedSections = (mask & ~existing.section_mask) !== 0;
  const newerKit = compareSemver(kitVersion, existing.kit_version) > 0;
  if (contentHash === existing.content_hash || (!addedSections && !newerKit)) {
    return json({
      status: "duplicate",
      message: "This device has already submitted these results for this firmware. Run additional benchmarks (Self-test, Ask the DSP, or Check QNN) to update your entry.",
    }, 409);
  }

  const maxUpdates = intEnv(env, "MAX_UPDATES_PER_FW", 4);
  if (existing.update_count >= maxUpdates) {
    return json({
      status: "limit_reached",
      message: "Maximum updates reached for this device and firmware.",
    }, 409);
  }

  await env.DB.prepare(
    `UPDATE submissions
        SET kit_version = ?, section_mask = ?, content_hash = ?, report_json = ?,
            status = 'pending', updated_date = ?, update_count = update_count + 1
      WHERE dedup_hash = ? AND firmware_key = ?`,
  ).bind(kitVersion, mask, contentHash, canonical, today, dedupHash, fwKey).run();

  return json({
    status: "accepted",
    action: "updated",
    firmware_key: fwKey,
    section_mask: mask,
  }, 200);
}

function checkAdminAuth(request, env) {
  if (!env.EXPORT_TOKEN || env.EXPORT_TOKEN.length < 16) return false;
  const auth = request.headers.get("authorization") || "";
  if (!auth.startsWith("Bearer ")) return false;
  return timingSafeEqual(auth.slice(7), env.EXPORT_TOKEN);
}

async function handleExport(request, env) {
  if (!checkAdminAuth(request, env)) {
    return json({ status: "unauthorized" }, 401);
  }
  const url = new URL(request.url);
  const statusFilter = url.searchParams.get("status") || "pending";
  if (!["pending", "approved", "rejected", "all"].includes(statusFilter)) {
    return json({ status: "error", message: "invalid status filter" }, 400);
  }
  // Never select dedup_hash; export only opaque sequential unit_alias + coarsened UTC dates + validated report JSON.
  const sql = statusFilter === "all"
    ? `SELECT u.unit_seq, s.device_class, s.firmware_key, s.status, s.submitted_date, s.updated_date, s.report_json
         FROM submissions s JOIN units u ON u.dedup_hash = s.dedup_hash
        ORDER BY u.unit_seq ASC, s.firmware_key ASC`
    : `SELECT u.unit_seq, s.device_class, s.firmware_key, s.status, s.submitted_date, s.updated_date, s.report_json
         FROM submissions s JOIN units u ON u.dedup_hash = s.dedup_hash
        WHERE s.status = ?
        ORDER BY u.unit_seq ASC, s.firmware_key ASC`;
  const stmt = statusFilter === "all" ? env.DB.prepare(sql) : env.DB.prepare(sql).bind(statusFilter);
  const { results } = await stmt.all();
  const rows = (results || []).map((r) => ({
    unit_alias: unitAlias(r.device_class, r.unit_seq),
    firmware_key: r.firmware_key,
    status: r.status,
    submitted_date: r.submitted_date,
    updated_date: r.updated_date,
    report: JSON.parse(r.report_json),
  }));
  return json({ schema_version: 1, count: rows.length, records: rows }, 200);
}

async function handleModerate(request, env) {
  if (!checkAdminAuth(request, env)) {
    return json({ status: "unauthorized" }, 401);
  }
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ status: "error", message: "Invalid JSON" }, 400);
  }
  if (!Array.isArray(body?.decisions) || body.decisions.length === 0 || body.decisions.length > 200) {
    return json({ status: "error", message: "decisions array (1..200) required" }, 400);
  }
  let updated = 0;
  for (const d of body.decisions) {
    if (!d || !["approved", "rejected"].includes(d.status) || typeof d.unit_alias !== "string" || typeof d.firmware_key !== "string") {
      return json({ status: "error", message: "invalid decision entry" }, 400);
    }
    const m = /^(thor|odin2_portal|other)-(\d{4,})$/.exec(d.unit_alias);
    if (!m) return json({ status: "error", message: `invalid unit_alias: ${d.unit_alias}` }, 400);
    const seq = parseInt(m[2], 10);
    const res = await env.DB.prepare(
      `UPDATE submissions SET status = ?
        WHERE firmware_key = ?
          AND device_class = ?
          AND dedup_hash = (SELECT dedup_hash FROM units WHERE unit_seq = ?)`,
    ).bind(d.status, d.firmware_key, m[1], seq).run();
    updated += res?.meta?.changes ?? 0;
  }
  return json({ status: "ok", updated }, 200);
}

export default {
  async fetch(request, env, _ctx, nowMs = Date.now()) {
    if (!env?.SERVER_PEPPER || env.SERVER_PEPPER.length < 16) {
      return json({ status: "error", message: "Server misconfigured" }, 500);
    }
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/v1/health") {
      return json({ ok: true, schema_version: 1 });
    }
    if (request.method === "GET" && url.pathname === "/v1/challenge") {
      return json(await issueChallenge(env, nowMs));
    }
    if (request.method === "POST" && url.pathname === "/v1/submit") {
      return handleSubmit(request, env, nowMs);
    }
    if (request.method === "GET" && url.pathname === "/v1/export") {
      return handleExport(request, env);
    }
    if (request.method === "POST" && url.pathname === "/v1/moderate") {
      return handleModerate(request, env);
    }
    return json({ status: "not_found" }, 404);
  },
};
