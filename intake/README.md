<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Thor NPU Kit — Anonymous Report Intake Worker

Zero-dependency Cloudflare Worker + D1 SQLite database that receives opt-in, anonymized hardware compatibility and NPU benchmark summaries (`schema/report-v1.schema.json`) from Thor NPU Kit.

## Privacy & Anti-Repeat Guarantees

- **No raw IP storage:** Client IPs are used only transiently for edge rate limiting and daily-salted HMAC buckets (`rate_buckets`) that auto-prune on the next UTC day. Raw IPs are never written to D1 or returned by `/v1/export`.
- **No raw device IDs:** The Android app sends `SHA-256("thor-npu-kit:dedup:v1:" + ANDROID_ID)`. The Worker re-hashes it with a server-only `SERVER_PEPPER` (`HMAC-SHA256`) as a private D1 deduplication key and **never** includes any hash in `/v1/export`.
- **Upsert-on-enrichment:** Submitting identical results for the same device + firmware returns `409 duplicate`. Running additional benchmarks later (e.g., submitting after Check and later completing Self-test and Check QNN) replaces that device's single row in place rather than creating a second unit.
- **Proof-of-Work challenge:** Every `POST /v1/submit` requires a fresh, single-use server-signed token from `GET /v1/challenge` plus a lightweight SHA-256 leading-zero nonce.
- **Quarantine before publication:** Every new or updated report lands with `status = 'pending'`. Nothing publishes automatically until reviewed/merged into the public CC0 dataset repository (`daniel-h-0/thor-npu-data`).

## 4-Step Deployment (One-Time Setup)

Requires a free Cloudflare account and Node.js 20+:

```sh
cd intake

# 1. Authenticate Wrangler (on Windows, add --device if Hyper-V reserves port 8976)
npx wrangler login

# 2. Create the D1 database and apply schema.sql
npx wrangler d1 create thor-npu-intake
# Copy the printed database_id into intake/wrangler.toml, then:
npx wrangler d1 execute thor-npu-intake --remote --file=schema.sql

# 3. Set the two private secrets (generate 32+ random hex bytes each)
npx wrangler secret put SERVER_PEPPER
npx wrangler secret put EXPORT_TOKEN

# 4. Deploy
npx wrangler deploy
```

Verify health:

```sh
curl -fsS https://<your-worker>.workers.dev/v1/health
# -> {"ok":true,"schema_version":1}
```

`app/build.ps1` defaults `-IntakeUrl` to the project's live Worker (`https://thor-npu-intake.thornpukit.workers.dev`). For a self-hosted fork, pass `-IntakeUrl https://<your-worker>.workers.dev` (or pass `-IntakeUrl ''` to disable network send).

## Upgrading an Existing D1 Database

Schema migrations live under `intake/migrations/`. Always export a remote backup before applying a migration:

```sh
cd intake
npx wrangler d1 export thor-npu-intake --remote --output=backup-pre-0002.sql
npx wrangler d1 execute thor-npu-intake --remote --file=migrations/0002_odin2_portal.sql
npx wrangler deploy
```

## Publishing to a Public Dataset Repo (`thor-npu-data`)

Live dataset & dashboard: **[daniel-h-0/thor-npu-data](https://github.com/daniel-h-0/thor-npu-data)** · **[daniel-h-0.github.io/thor-npu-data](https://daniel-h-0.github.io/thor-npu-data/)**.

To mirror this setup in your own data repository, copy `sync-workflow.example.yml` into `.github/workflows/sync.yml` (setting repository variable `INTAKE_URL` and secret `EXPORT_TOKEN`), enable GitHub Pages via workflow deployment (`site/`), and merge each daily (`06:00 UTC`) or manually triggered sync PR after reviewing the diff.

## Local Tests

```sh
node --test intake/test/worker.test.mjs
```
