-- SPDX-License-Identifier: GPL-3.0-or-later
-- Cloudflare D1 schema for Thor NPU Kit anonymous report intake (private quarantine & deduplication).
-- Raw IP addresses and raw ANDROID_ID values are NEVER stored in any table.

CREATE TABLE IF NOT EXISTS units (
    unit_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_hash TEXT NOT NULL UNIQUE,
    device_class TEXT NOT NULL CHECK (device_class IN ('thor', 'odin2_portal', 'other')),
    first_seen_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
    dedup_hash TEXT NOT NULL,
    firmware_key TEXT NOT NULL,
    device_class TEXT NOT NULL CHECK (device_class IN ('thor', 'odin2_portal', 'other')),
    kit_version TEXT NOT NULL,
    section_mask INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    report_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    submitted_date TEXT NOT NULL,
    updated_date TEXT NOT NULL,
    update_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (dedup_hash, firmware_key),
    FOREIGN KEY (dedup_hash) REFERENCES units(dedup_hash)
);

CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions(status, device_class);

-- Short-lived single-use challenge ids to stop replay within the challenge TTL.
CREATE TABLE IF NOT EXISTS used_challenges (
    challenge_id TEXT PRIMARY KEY,
    expires_at INTEGER NOT NULL
);

-- Daily salted HMAC-hashed IP counters (raw IP is never stored; prior days are pruned on each submit).
CREATE TABLE IF NOT EXISTS rate_buckets (
    bucket_hash TEXT PRIMARY KEY,
    day TEXT NOT NULL,
    hits INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rate_buckets_day ON rate_buckets(day);
