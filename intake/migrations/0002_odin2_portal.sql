-- SPDX-License-Identifier: GPL-3.0-or-later
-- Cloudflare D1 migration 0002: widen device_class CHECK constraint on units and submissions
-- to admit 'odin2_portal' alongside 'thor' and 'other', preserving all existing rows, unit_seq
-- assignments, and AUTOINCREMENT counter.
--
-- Always export a remote backup first:
--   npx -y wrangler d1 export thor-npu-intake --remote --output=backup-pre-0002.sql
--   npx -y wrangler d1 execute thor-npu-intake --remote --file=migrations/0002_odin2_portal.sql

CREATE TABLE units_new (
    unit_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_hash TEXT NOT NULL UNIQUE,
    device_class TEXT NOT NULL CHECK (device_class IN ('thor', 'odin2_portal', 'other')),
    first_seen_date TEXT NOT NULL
);

INSERT INTO units_new (unit_seq, dedup_hash, device_class, first_seen_date)
SELECT unit_seq, dedup_hash, device_class, first_seen_date FROM units;

CREATE TABLE submissions_new (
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
    FOREIGN KEY (dedup_hash) REFERENCES units_new(dedup_hash)
);

INSERT INTO submissions_new (
    dedup_hash, firmware_key, device_class, kit_version, section_mask, content_hash,
    report_json, status, submitted_date, updated_date, update_count
)
SELECT
    dedup_hash, firmware_key, device_class, kit_version, section_mask, content_hash,
    report_json, status, submitted_date, updated_date, update_count
FROM submissions;

DROP TABLE submissions;
DROP TABLE units;

ALTER TABLE units_new RENAME TO units;
ALTER TABLE submissions_new RENAME TO submissions;

CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions(status, device_class);
