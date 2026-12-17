# TDD: Optional Batch Inference for Call Import Evaluations

**Status:** Implemented (Dec 2026)
**Owner:** Platform / Voice Evals
**Linear:** [EFF-106 — Batch output for running bulk evals](https://linear.app/efficientai/issue/EFF-106/batch-output-for-running-bulk-evals)
**Branch:** `batch-inference`
**Confluence:** [EAI Tech Docs → Imports → TDD: Eval batch inference (provider batching)](https://efficientai.atlassian.net/wiki/spaces/ETD/pages/99614721)

---

## 1. TL;DR

- When you run an evaluation on a call import, the **LLM judge** scores every call. Today it does that **live**, one call at a time, through LiteLLM.
- OpenAI, Anthropic and Google all offer a **Batch API**: you upload all requests in one file, they process it within 24 hours, and they charge **50% of the normal token price**.
- We added an **opt-in checkbox** — "Use provider batch inference" — when starting a run. Default stays **live (sync)**. Nothing changes for anyone who does not tick it.
- With batch on, transcription, diarisation, audio metrics and WER/CER still run on our workers exactly as before. **Only the LLM judge step is deferred** and sent as one batch job.
- A background poller checks the provider every few minutes, downloads results when ready, writes scores to each row, and records usage at **half price**.
- Verified live: a 277-row `gpt-5-nano` run scored 277/277 in **one batch job**, cost **$0.046 (≈ ₹4.27)**. The same tokens on the live path would have cost **≈ ₹8.54**. Exactly 50%.

---

## 2. Glossary (read this first)

| Term | Meaning in this doc |
| --- | --- |
| **Evaluation / run** | One "Run evaluation" on a call import. Row in `call_import_evaluations`. |
| **Eval row** | One call inside that run. Row in `call_import_evaluation_rows` (lives on a shard when sharding is on). |
| **Sync / live mode** | Existing behaviour. Each eval row calls the LLM immediately via LiteLLM. |
| **Batch mode** | New opt-in behaviour. LLM calls are collected and sent to the provider's Batch API. |
| **Judge** | The LLM that scores metrics (e.g. "Greeting", "Empathy"). Not the transcription/diarisation LLM. |
| **Parked row** | An eval row whose local work is done and which is waiting for the batch. Marked with `celery_task_id = "batch-wait"` and `status = "pending"`. |
| **Bucket** | A group of metrics that share the same `(provider, model, llm_config, credential)`. One run can have several buckets if some metrics use a different model. |
| **Chunk** | One provider batch file. A bucket is split into chunks of at most **10,000 rows or 150 MB**. |
| **Batch job** | Our record of one chunk sent to a provider. Row in `eval_batch_jobs`. |
| **Attempt** | A numbered wave of batch jobs. Attempt 1 is the first submit; a provider failure or a user "Retry failed" creates attempt 2, 3, … |
| **Beat** | Celery Beat — the scheduler that runs periodic tasks. |
| **`custom_id`** | The ID we stamp on each request line so we can match the provider's answer back to the eval row. |

---

## 3. Why we built this

| Problem | Effect |
| --- | --- |
| Bulk evals on 15k–50k calls make 15k–50k live LLM calls | High token bill, rate-limit pressure on customer keys |
| Customers who don't need results in minutes still pay full price | No cheaper option |
| Providers already sell a 50%-off asynchronous tier | We were not using it |

**Goal:** give customers a checkbox that halves judge token cost when they can wait up to 24 hours, without changing anything for users who don't opt in.

**Non-goals:**
- Batching transcription (STT) or diarisation. Those stay live.
- Batching through OpenRouter, Azure, Bedrock, Together, LiteLLM proxies or gateway-managed keys (see §12).
- Making batch the default.

---

## 4. What actually goes through batch (and what doesn't)

A call import evaluation has several stages. Only one of them changes.

| Stage | Where it runs | Sync mode | Batch mode |
| --- | --- | --- | --- |
| 1. Recording fetch / transcription (STT) | Our Celery workers | Live | **Live (unchanged)** |
| 2. Diarisation (LLM splits speakers) | Our Celery workers | Live | **Live (unchanged)** |
| 3. Audio metrics | Audio-metrics worker | Live | **Live (unchanged)** |
| 4. Computed metrics (WER / CER) | Row worker | Live | **Live (unchanged)** |
| 5. **LLM judge metrics** | LLM provider | Live call per row | **Collected → one provider batch job** |
| 6. Usage / billing | Usage pipeline | Full price | **0.5× token price** |

So if someone asks "does batch make transcription cheaper?" — no. Only the judge LLM call.

If a run has **no LLM judge metrics** (only audio / WER / CER), batch mode is blocked because there is nothing to batch.

---

## 5. High-level architecture

```mermaid
flowchart TD
  UI["Run evaluation modal\n(checkbox: Use provider batch inference)"] --> API["POST /call-imports/{id}/evaluations\ninference_mode = sync | batch"]
  API --> V{"inference_mode"}
  V -->|sync - default| LIVE["Existing path:\nrow worker calls LiteLLM live"]
  V -->|batch| CHECK["assert_batch_mode_allowed\nprovider + model + direct key + has LLM metrics"]
  CHECK -->|rejected| E400["HTTP 400 - import untouched"]
  CHECK -->|ok| CREATE["Create evaluation\ninference_mode=batch, batch_collecting=true"]
  CREATE --> DISPATCH["Fair dispatch\n(same as sync)"]
  DISPATCH --> LOCAL["Transcribe / diarise / audio / WER-CER\non existing workers"]
  LOCAL --> PARK["Park row\ncelery_task_id='batch-wait'"]
  PARK --> SCHED["schedule_eval_batch_submit\n(Redis-deduped)"]
  SCHED --> SUBMIT["submit_eval_batch task\n(eval-control queue)"]
  SUBMIT --> GATE{"All rows parked\nor terminal?"}
  GATE -->|no| WAIT["Wait - try again later"]
  GATE -->|yes| PLAN["Plan + seal every row's buckets"]
  PLAN --> BUILD["Build JSONL per bucket\nchunk at 10k rows / 150 MB"]
  BUILD --> PROVIDER["Upload + create batch\nOpenAI / Anthropic / Gemini"]
  PROVIDER --> JOB["eval_batch_jobs row\nstatus=submitted"]
  BEAT["Celery Beat every 120s\npoll_eval_batch_jobs"] --> POLL["Poll due jobs\n(lease + atomic claim)"]
  JOB --> POLL
  POLL -->|completed| INGEST["Download JSONL\nparse, map by custom_id"]
  INGEST --> WRITE["Write scores to rows\nunder row locks, per shard"]
  WRITE --> USAGE["Record usage\nbilling_tier=batch → 0.5×"]
  WRITE --> DONE["Rows completed / failed\nevaluation rolls up"]
  POLL -->|failed / expired| RESUB["Resubmit next attempt\n(max 2 per wave)"]
```

### Components at a glance

| Component | File | Job |
| --- | --- | --- |
| Run modal checkbox | `frontend/src/pages/callImports/components/importDetail/ImportRunEvaluationModal.tsx` | Lets user opt in; disabled with a reason when not eligible |
| Eligibility helper (UI) | `frontend/src/pages/callImports/batchInferenceEligibility.ts` | One shared rule set for checkbox + submit + retry modal |
| Create API | `app/services/call_imports/evaluation_create.py` | Validates and stores `inference_mode` |
| Batch validation | `app/services/evaluation/batch_runs.py` → `assert_batch_mode_allowed` | Rejects unsupported provider/model/key with HTTP 400 |
| Park decision | `batch_runs.py` → `should_park_for_batch`, `park_eval_row_for_batch` | Decides a row should wait instead of calling the LLM |
| Park call sites | `app/workers/concurrency/eval_dispatch.py`, `app/workers/tasks/evaluate_call_import_row.py`, `app/workers/tasks/evaluate_call_import_row_audio.py` | Park after local work finishes |
| Submit coordinator | `batch_runs.py` → `submit_ready_evaluation` | Gate, plan, seal, chunk, submit |
| JSONL + parsing helpers | `app/services/evaluation/batch_schema.py` | Request lines per provider, schema cleaning, output parsing, chunk spool, poll cadence |
| Provider HTTP client | `app/services/evaluation/batch_provider.py` | Upload, create, poll, download, cancel for 3 providers |
| Celery tasks | `app/workers/tasks/poll_eval_batch_jobs.py` | `submit_eval_batch`, `poll_eval_batch_jobs` |
| Beat schedule | `app/workers/config.py` | `poll-eval-batch-jobs` every 120 s |
| Usage pricing | `app/services/usage/pricing.py` → `rate_multiplier_for_context` | `billing_tier == "batch"` → 0.5× |
| Detail UI | `frontend/src/pages/callImports/CallImportEvaluationDetail.tsx` (`BatchInferencePanel`) | Shows chunks, status, scored/failed counts |
| DB migration | `app/migrations/122_eval_batch_jobs.py`, `123_eval_batch_job_metric_ids.py` | New columns + table |

---

## 6. Data model

### 6.1 New columns on `call_import_evaluations` (catalog DB)

| Column | Type | Default | Meaning |
| --- | --- | --- | --- |
| `inference_mode` | `VARCHAR(16)` | `'sync'` | `sync` or `batch`. Chosen at create time; can flip to `batch` on a bulk retry. |
| `batch_collecting` | `BOOLEAN` | `false` | `true` while the run is still gathering parked rows / waiting to submit. Turned off when nothing more will be submitted. |

### 6.2 New table `eval_batch_jobs` (catalog DB)

One row = one provider batch file (one chunk).

| Column | Meaning |
| --- | --- |
| `id` | Our job id |
| `evaluation_id` | FK → `call_import_evaluations` (`ON DELETE CASCADE`) |
| `chunk_index` | 0, 1, 2… within a bucket and attempt |
| `attempt` | Wave number (1 = first submit) |
| `provider`, `model`, `credential_id` | Who we sent it to and with which key |
| `llm_bucket_key` | JSON `[provider, model, config_key, credential_id]` — identifies the bucket |
| `provider_batch_id` | OpenAI `batch_…`, Anthropic `msgbatch_…`, Gemini `batches/…` |
| `input_file_id`, `output_file_id`, `error_file_id` | Provider file handles |
| `status` | See §7.2 |
| `system_prompt_snapshot`, `response_schema_snapshot` | What we sent, for debugging (never loaded by list APIs) |
| `metric_ids` | Metrics this bucket scores. Ingest only writes these keys. |
| `row_ids` | Eval row ids in this chunk (up to 10k UUIDs) |
| `total_rows`, `succeeded_rows`, `failed_rows` | Counters shown in UI |
| `error_message` | Last provider / download / ingest error |
| `submitted_at`, `next_poll_at`, `completed_at` | Timing |

Constraints and indexes:
- `UNIQUE (evaluation_id, llm_bucket_key, chunk_index, attempt)` — prevents double-submitting the same chunk.
- `INDEX (status, next_poll_at)` — the Beat poller's lookup.
- `INDEX (evaluation_id)`.

### 6.3 Row-level metadata in `metric_scores` (shard DB)

We do not add columns to `call_import_evaluation_rows`. Batch bookkeeping lives inside the existing `metric_scores` JSON under reserved keys (hidden from the UI and API metric lists):

| Key | Shape | Meaning |
| --- | --- | --- |
| `_batch` | `{"planned": [...bucket keys], "expected": N, "done": {bucket_key: "ok" \| "error"}, "sealed": true}` | Which buckets this row is waiting on, and which have reported back. Removed when the row finishes. |
| `_batch_sync` | `true` | "Score this row live even though the run is in batch mode." Set by single-row retry and metric re-runs. |

Plus the row's existing fields used as markers:
- `celery_task_id = "batch-wait"` → row is parked.
- `status = "pending"` while parked.

### 6.4 Redis keys

| Key | TTL | Purpose |
| --- | --- | --- |
| `eval:batch_submit:{evaluation_id}` | 900 s | Lock: only one submit per evaluation at a time |
| `eval:batch_submit_sched:{evaluation_id}` | 5 s | Dedupe: 50,000 parked rows enqueue a handful of submit tasks, not 50,000 |
| `eval:batch_poll:{job_id}` | 600 s | Lease: overlapping Beat ticks cannot poll/ingest the same job |
| `eval:batch_usage:{job_id}:{row_id}:{bucket_key}` | 14 days | Idempotency: a replayed ingest never bills a row twice |

If Redis is down, locks fall back to "allowed" (logged as a warning). Postgres atomic status updates still prevent double ingest.

---

## 7. State machines

### 7.1 Eval row (batch mode)

```mermaid
stateDiagram-v2
  [*] --> pending: row created
  pending --> running: dispatched to local worker\n(transcribe / audio / WER)
  running --> parked: local work done,\nLLM metrics remain
  pending --> parked: nothing local to do
  parked --> parked: planned + sealed\n(_batch.planned, sealed=true)
  parked --> completed: every planned bucket = ok
  parked --> failed: any bucket = error\nor batch gave up
  parked --> failed: user cancel
  completed --> [*]
  failed --> pending: user Retry failed
```

"Parked" is not a separate DB status — it is `status='pending'` + `celery_task_id='batch-wait'`.

### 7.2 Batch job (`eval_batch_jobs.status`)

```mermaid
stateDiagram-v2
  [*] --> pending_submission: row inserted before upload
  pending_submission --> submitted: provider accepted
  pending_submission --> failed: upload/create error\nor worker crashed (>30 min)
  submitted --> in_progress: provider says running
  in_progress --> in_progress: polled, not done
  in_progress --> ingesting: provider says completed\n(atomic claim)
  ingesting --> completed: results written
  ingesting --> in_progress: download/ingest error\n(retry download later)
  in_progress --> failed: provider failed
  in_progress --> expired: 24h passed
  submitted --> cancelled: user cancel / delete
  in_progress --> cancelled: user cancel / delete
  completed --> [*]
  failed --> [*]
  expired --> [*]
  cancelled --> [*]
```

"Active" statuses (used to decide whether anything is still in flight): `pending_submission`, `submitted`, `in_progress`, `ingesting`.

### 7.3 Evaluation (batch-specific flags)

| Phase | `status` | `batch_collecting` | Has active jobs? |
| --- | --- | --- | --- |
| Rows transcribing / parking | `running` | `true` | no |
| Batch submitted, waiting on provider | `running` | `true` | yes |
| All results ingested | `completed` / `partial` / `failed` | `false` | no |
| User cancelled | `cancelled` | `false` | no (all cancelled) |

---

## 8. End-to-end flow, step by step

We'll follow a 277-row run with one judge model (`openai / gpt-5-nano`).

### Step 1 — User opts in (UI)

1. User opens **Run evaluation**, picks metrics, picks the judge model.
2. The checkbox **"Use provider batch inference"** is enabled only if `batchInferenceBlockReason(...)` returns `null`. It checks every judge the run will use (run model, per-metric overrides, classification model):
   - provider must be `openai`, `anthropic` or `google`
   - Google model must be a Gemini model
   - model must not be a JEV/TEV classifier
   - gateway-managed credentials must use a gateway-batch provider (OpenAI, Azure, AWS, Anthropic, Google) with LLM gateway enabled
   - at least one LLM metric must be selected
3. If blocked, the checkbox is disabled and shows the reason in amber text.
4. On submit, the request carries `inference_mode: "batch"` (or `"sync"`).

### Step 2 — API validation (before anything is mutated)

`create_call_import_evaluations` → `assert_batch_mode_allowed(...)`:

1. Resolves the judge for every LLM metric (same resolver the live worker uses: `resolve_metric_llm_config`). Audio-only and computed metrics are skipped.
2. Runs `judge_buckets_block_reason` → same rules as the UI.
3. For each distinct `(provider, credential)` it calls `resolve_batch_credentials(...)`. That uses the **same routing as live LiteLLM calls** (`resolve_effective_routing`). Gateway-managed keys succeed when the provider is gateway-batch-capable and gateway settings are configured; otherwise → **HTTP 400**.

This happens **before** a mapped import is switched to "processing", so a rejected request leaves the import exactly as it was.

The evaluation is created with `inference_mode='batch'` and `batch_collecting=true`.

### Step 3 — Normal dispatch, but rows park instead of calling the LLM

Rows go through the **same fair-dispatch system** as sync runs (workspace round-robin, concurrency limits). For each row:

```text
should_park_for_batch(evaluation, restricted_metric_ids, eval_row) is True when:
  - evaluation.inference_mode == "batch"
  - evaluation.batch_collecting == True
  - this is NOT a metric-subset re-run (restricted_metric_ids empty)
  - the row does NOT carry _batch_sync
```

Three places can park a row:

| Where | When |
| --- | --- |
| `eval_dispatch.py` | Row needs no local work at all (e.g. production transcript, no WER/CER) → park immediately, no worker slot used |
| `evaluate_call_import_row.py` | After WER/CER and other computed metrics → `_defer_batch_llm_after_local` keeps those scores and parks |
| `evaluate_call_import_row_audio.py` | After audio metrics → park if LLM metrics remain |

Parking = `status='pending'`, `celery_task_id='batch-wait'`, then `schedule_eval_batch_submit(evaluation_id)`.

**Fair-dispatch continuation:** a workspace turn that only parks rows does not consume worker slots, so it would otherwise stop after one page and wait for the next 2-minute Beat tick. When a turn fills its batch size with parked rows and more pending rows exist, fair dispatch schedules itself again in 1 second.

### Step 4 — Submit gate

`schedule_eval_batch_submit` enqueues `submit_eval_batch` (queue `eval-control`, 5 s countdown), deduped by Redis for 5 s.

`submit_ready_evaluation`:

1. Skip unless `inference_mode == batch` and `batch_collecting == true`.
2. Take the per-evaluation Redis lock.
3. Skip if a job is already active.
4. Check the **collecting gate** by counting rows across shards:

| Gate | Condition | Action |
| --- | --- | --- |
| `wait` | Not all rows created yet, or some rows still pending/running **without** `batch-wait` (still transcribing) | Schedule one deduped fair-dispatch kick, return |
| `submit` | Every row is parked or terminal, at least one parked | Continue |
| `idle` | Every row is already terminal | Turn off `batch_collecting`, done |

5. Check attempt budget for this wave (see §10). Over budget → fail parked rows.

**Why wait for every row?** One submission per run gives the biggest file and the fewest jobs. It also keeps the status simple. The cost is that a slow transcription delays the whole batch.

### Step 5 — Bucketing

`build_llm_config_buckets` (same function the live worker uses) groups metrics by `(provider, model, llm_config, credential)`.

Example: 5 metrics on `gpt-5-nano`, 1 metric overridden to `claude-sonnet` → **2 buckets**. Each row will appear in both batch files, and finishes only when **both** have reported.

### Step 6 — Plan and seal (before any upload)

This is a safety step added to fix a race.

1. **Plan pass:** for every bucket, walk every parked row and record `_batch.planned += [bucket_key]` (no upload yet). The prompt is built to check the row has something to send, then thrown away; nothing is written to disk. This pass commits **once per row per bucket**.
2. **Seal pass:** mark every parked row `_batch.sealed = true`. Rows with nothing planned (e.g. every metric skipped as not applicable) are finished right away. This pass commits **every 500 rows** per shard.

**Why:** before this fix, chunk 1 could be uploaded, finish, and be ingested while rows for chunk 2 were still unsealed. Ingest would see "1 of 1 buckets done" and complete the row too early. Now every row knows its full bucket list before the first byte leaves our servers.

### Step 7 — Build JSONL and chunk

For each bucket, `_iter_bucket_lines` walks parked rows (100 per page, across all shards) and for each row:

1. `categorize_row_metrics` → which metrics apply to this row (transcript-based vs comparison metrics, skipped ones).
2. Builds the **same prompt the live judge uses** via `build_standard_judge_request` (transcript, all-columns block, comparison pair, metric groups).
3. Builds a **per-row JSON response schema** from only the metrics eligible for that row (`build_response_schema`).
4. Produces one provider-specific JSONL line (§9).
5. `custom_id = "<eval_row_id>"` for bucket 0, `"<eval_row_id>_<bucket_index>"` for later buckets.

Lines are streamed into `JsonlChunkSpool`, which writes to a temp file (`/tmp/eval-batch-*.jsonl`) and rotates when either limit is hit:

| Limit | Value | Constant |
| --- | --- | --- |
| Rows per chunk | **10,000** | `BATCH_CHUNK_MAX_ROWS` |
| Bytes per chunk | **150 MB** | `BATCH_CHUNK_MAX_BYTES` |

Each line is written to the temp file as soon as it is built, so the request bodies never pile up in memory. Only the eval row ids of the open chunk (at most 10,000 UUIDs) are kept in a Python list. When a chunk closes, it is uploaded and then deleted before the next one is uploaded. At the moment of upload there are two files on disk: the closed chunk (≤ 150 MB) and the new one, which holds a single line so far. See §17.1 for the full memory and disk picture.

| Run size | Chunks (one bucket) |
| --- | --- |
| 277 rows | 1 |
| 10,000 rows | 1 |
| 15,000 rows | 2 |
| 50,000 rows | 5 |

### Step 8 — Submit to provider

For each closed chunk (`_submit_chunk_file`):

1. Insert `eval_batch_jobs` row with `status='pending_submission'`, `row_ids`, `metric_ids`, prompt/schema snapshots. Commit.
2. Resolve the API key again.
3. Upload + create batch (§9). OpenAI streams the file from disk. Anthropic and Gemini read the whole chunk file into memory first (§17.1).
4. Re-read the job. If it was cancelled while we were uploading, cancel the provider batch we just created.
5. Store `provider_batch_id`, set `status='submitted'`, `submitted_at`, `next_poll_at`.

If a crash happens between step 1 and step 5, the job stays `pending_submission`. After 30 minutes the recovery sweep (§11) marks it failed and resubmits.

### Step 9 — Poll

Celery Beat runs `poll_eval_batch_jobs` every **120 seconds** on the `eval-control` queue.

Each tick:
1. **Recover stuck jobs** (§11), up to 10 per tick.
2. Load up to **25** jobs with `status in (submitted, in_progress)` and `next_poll_at <= now`.
3. For each: take the Redis poll lease, then atomically flip it to `in_progress` with an `UPDATE … WHERE status IN (…)`. If 0 rows updated, another tick owns it — skip.
4. Call the provider's status endpoint.
5. Also check up to **20** evaluations still collecting and try to submit them (catches anything a missed task left behind).

Poll cadence per job (`next_poll_at`):

| Job age since submit | Poll every |
| --- | --- |
| < 15 min | 2 min |
| 15 min – 2 h | 5 min |
| 2 h – 24 h | 15 min |
| ≥ 24 h | Treat as **expired** |

(Beat ticks every 2 min, so the effective minimum is 2 min.)

### Step 10 — Ingest

When the provider says "completed":

1. Atomic claim: `UPDATE … SET status='ingesting' WHERE status IN ('submitted','in_progress')`. Only one worker wins.
2. **Download** output (and error file for OpenAI) **into memory** as raw bytes. Nothing is written to disk. JSONL is never parsed as one JSON document.
   - If the download fails (network, 5xx), the job goes back to `in_progress` and we retry the **download** on the next poll. We never rerun the provider job just because we couldn't fetch the file.
3. Sanity checks: empty output, or an HTML/JSON error page instead of JSONL → retry later.
4. **Parse** each line independently. A malformed line becomes an error for that one row only.
5. Index by `custom_id`. Any `row_id` in the job that is missing from the output is marked `"missing from batch output"`.
6. For each shard, in pages of 500 ids, under `SELECT … FOR UPDATE` on each row:
   - Skip rows that are no longer pending/running, or that carry `_batch_sync` (being scored live).
   - Parse the model's JSON with the **same parser as the live path** (`_parse_llm_response`, `_map_evaluation_to_metrics`).
   - Keep only this job's `metric_ids`.
   - `fold_bucket_result`: add `_batch.done[bucket_key] = ok | error`, merge scores.
   - When `len(done) == expected` and `sealed`: row becomes `completed` (all ok) or `failed` (any error). `_batch` meta is removed.
   - Commit every 200 writes.
7. After commit: record usage for each successful row (§13), discovered labels, recording-minute billing, and roll up evaluation counters.
8. Re-read the job. If it was cancelled during ingest, stop. Otherwise set `completed`, store `succeeded_rows` / `failed_rows` (only rows actually written are counted).
9. If no active jobs remain and no rows are parked, turn off `batch_collecting`.

---

## 9. Provider adapters

All three are called **directly over HTTPS** with `httpx`, not via LiteLLM (§14 explains why).

### 9.1 OpenAI

| Step | Call |
| --- | --- |
| Upload | `POST https://api.openai.com/v1/files` (multipart, `purpose=batch`), streamed from the temp file |
| Create | `POST /v1/batches` `{input_file_id, endpoint: "/v1/chat/completions", completion_window: "24h"}` |
| Poll | `GET /v1/batches/{id}` |
| Download | `GET /v1/files/{output_file_id}/content` and `{error_file_id}` |
| Cancel | `POST /v1/batches/{id}/cancel` |

Request line:

```json
{"custom_id": "<row_id>", "method": "POST", "url": "/v1/chat/completions",
 "body": {"model": "gpt-4o", "messages": [...], "max_tokens": 2000, "temperature": 0.3,
          "response_format": {"type": "json_schema",
                              "json_schema": {"name": "call_evaluation", "strict": false, "schema": {...}}}}}
```

- Reasoning models (`o1`, `o3`, `o4`, `gpt-5*`, with or without `openai/` prefix) get `max_completion_tokens` and **no** `temperature` / sampling params.
- Other models also receive `top_p`, `top_k`, `frequency_penalty`, `presence_penalty`, `seed` from the run's `llm_config` when set.

### 9.2 Anthropic

| Step | Call |
| --- | --- |
| Create | `POST https://api.anthropic.com/v1/messages/batches` `{"requests": [...]}` (requests sent inline, no file upload) |
| Poll | `GET /v1/messages/batches/{id}` — `processing_status: ended` → completed |
| Download | `GET {results_url}` |
| Cancel | `POST /v1/messages/batches/{id}/cancel` |

Request:

```json
{"custom_id": "<row_id>",
 "params": {"model": "claude-...", "max_tokens": 2000, "temperature": 0.3,
            "system": [{"type": "text", "text": "...", "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": "..."}],
            "output_config": {"format": {"type": "json_schema", "schema": {...}}}}}
```

- Structured output requires **closed objects**: we set `additionalProperties: false` and list every property in `required` (`anthropic_output_schema`).
- System prompt is marked cacheable, so identical system prompts across rows hit Anthropic's prompt cache.
- `top_p` / `top_k` forwarded when set.

### 9.3 Google Gemini (Developer API, AI Studio keys)

| Step | Call |
| --- | --- |
| Upload start | `POST https://generativelanguage.googleapis.com/upload/v1beta/files` (resumable, returns upload URL) |
| Upload bytes | `POST <upload_url>` with `X-Goog-Upload-Command: upload, finalize` |
| Wait | `GET /v1beta/files/{id}` until `state == ACTIVE` (up to 5 tries) |
| Create | `POST /v1beta/models/{model}:batchGenerateContent` `{"batch": {"displayName": "call-import-eval", "inputConfig": {"fileName": "files/<id>"}}}` |
| Poll | `GET /v1beta/batches/{id}` |
| Download | `GET /download/v1beta/{file}:download?alt=media` |
| Cancel | `POST /v1beta/batches/{id}:cancel` |

Request line:

```json
{"key": "<row_id>",
 "request": {"system_instruction": {"parts": [{"text": "..."}]},
             "contents": [{"role": "user", "parts": [{"text": "..."}]}],
             "generationConfig": {"responseMimeType": "application/json", "responseSchema": {...},
                                  "maxOutputTokens": 4096, "temperature": 0.3,
                                  "thinkingConfig": {...}}}}
```

- `responseSchema` is cleaned by `sanitize_gemini_schema`: drops `$defs`, `$ref`, `$schema`, `title`, `additionalProperties`, `definitions`; collapses `anyOf/oneOf/allOf` to `STRING`; upper-cases types (`OBJECT`, `STRING`, …).
- Thinking config mirrors the live judge: Gemini 2.5 Flash → budget 0; 2.5 Pro → budget 128 (Pro can't disable thinking); Gemini 3 Pro → `LOW`; Gemini 3 Flash → `MINIMAL`.
- `topP`, `topK`, `seed` forwarded when set.
- **Free-tier keys:** Google returns `400 FAILED_PRECONDITION: Precondition check failed` for every batch create when the project isn't on paid billing. We detect this (`gemini_batch_refusal_message`), fail the parked rows with a clear message ("Link the Google AI project to a paid billing account…"), and stop. We do not burn retry attempts on it.

### 9.4 Credentials

`resolve_batch_credentials` uses the **same** `llm_service._resolve_credential_context` + `resolve_effective_routing` as live calls, so the pinned credential, org default and routing settings all behave the same.

- **Gateway routing** (including gateway-managed keys) → Bifrost `/openai` batch or LiteLLM Proxy batch for OpenAI, Azure, AWS, Anthropic, Google.
- **Direct** credentials for native Anthropic/Gemini → official provider batch hosts (endpoint_url ignored for those two).

---

## 10. Retries

### 10.1 Automatic retries (provider side)

If a provider job **fails** or **expires**, the next submit for that evaluation creates a new attempt. Rows already covered by a still-healthy job in that attempt are skipped.

- `MAX_BATCH_ATTEMPTS = 2` per wave. After 2 failed/expired attempts in the current wave, remaining parked rows are failed with "Batch inference failed after retrying the provider job."
- A "wave" starts at `evaluation.started_at`. Every user retry resets `started_at`, so a user retry always gets a fresh budget.
- New attempt number = `max(attempt across all jobs for this evaluation) + 1`. This guarantees no clash with `uq_eval_batch_job_chunk`, even after a completed wave.

### 10.2 User retries

| Action | Mode | What happens |
| --- | --- | --- |
| **Retry failed** (bulk, from header) | Checkbox in modal. Defaults **on** for batch runs, **off** for sync runs. | **Batch:** failed rows reset to pending with clean `metric_scores`, `inference_mode='batch'`, `batch_collecting=true`, new attempt wave, submit scheduled. **Sync:** rows get `_batch_sync` and score live. |
| **Retry this row** (single row) | Always **live** | Row gets `_batch_sync`. Other parked rows keep waiting. |
| **Re-run metrics** (subset of metrics) | Always **live** | Rows get `_batch_sync`; only those metric keys are cleared. |

Bulk batch retry is validated with `assert_batch_mode_allowed` first, so switching the retry LLM to OpenRouter (for example) with the checkbox on returns HTTP 400 instead of silently going live.

**Why single-row stays live:** submitting a batch job for one row is pointless — it saves fractions of a cent and makes the user wait hours.

---

## 11. Cancel, delete, crash recovery

| Scenario | Behaviour |
| --- | --- |
| **User cancels run** | If the run is still `running` (sticky-status check passes): set `batch_collecting=false`, call provider cancel on every active job, mark jobs `cancelled`, then cancel rows. `batch-wait` is not a real Celery task id, so it is skipped when revoking. |
| **User deletes evaluation** | `cancel_evaluation_batches` first, then teardown. |
| **User deletes whole import** | At the start of every delete chunk, cancel provider batches for all evaluations of the import **before** deleting rows. Providers stop processing (and billing) right away. |
| **Job cancelled while ingesting** | Ingest re-reads the job before marking it complete; a cancelled job stays cancelled. |
| **Job cancelled while uploading** | After provider create returns, we re-read; if cancelled, we cancel the provider batch we just made. |
| **Worker crash mid-submit** (`pending_submission` > 30 min) | Marked failed; if a provider id was saved, provider batch cancelled; submit retried. |
| **Worker crash mid-ingest** (`ingesting` > 30 min) | Reset to `in_progress`, polled again; ingest is idempotent (bucket already in `done` is a no-op, usage key in Redis prevents double billing). Jobs submitted < 25 h ago are left for the normal poller. |
| **Stale-run sweeper** | Normal runs are auto-aborted after 24 h. Batch runs get **25 h from the latest submit** (provider's 24 h + 1 h buffer), or **48 h from start** while still collecting. |

---

## 12. Supported / not supported

Eval batching uses **four paths**: **LiteLLM** `create_file` + `create_batch` (OpenAI-shaped JSONL), **OpenRouter**'s async Batch API (inline `requests`), **native HTTP** for direct **Anthropic** / **Gemini AI Studio** keys, and **LLM gateway batch** (Bifrost `/openai` Files + Batch API, or LiteLLM Proxy `/v1/batches`) when the credential routes through the org gateway — including **gateway-managed** integrations with no stored provider secret.

| Judge setup | Batch? | Why |
| --- | --- | --- |
| OpenAI direct key | ✅ | LiteLLM batch → OpenAI Batch API |
| Azure OpenAI | ✅ | LiteLLM batch (`custom_llm_provider=azure`) |
| AWS Bedrock | ✅ | LiteLLM batch (`custom_llm_provider=bedrock`) |
| Mistral, xAI (direct keys) | ✅ | LiteLLM batch when the installed LiteLLM version supports the provider |
| Anthropic direct key | ✅ | Native Messages Batches API (`/v1/messages/batches`) |
| Google Gemini (AI Studio key) | ✅ | Native resumable upload + `batchGenerateContent` (not Vertex) |
| OpenRouter + model with `:batch` in `models.json` | ✅ | OpenRouter Batch API (`POST /api/v1/batches`) |
| OpenRouter model with no batch catalog entry | ❌ | OpenRouter returns 400 |
| Calling `:batch` on the **live** chat endpoint | ❌ | That is not the async Batch API |
| OpenRouter, Together, custom via LiteLLM only | ❌ | Use OpenRouter batch where available |
| Gateway-managed (Bifrost / LiteLLM Proxy) for OpenAI, Azure, AWS, Anthropic, Google | ✅ | Bifrost OpenAI-shaped batch API or LiteLLM Proxy `litellm_proxy` batch |
| Gateway-managed for Mistral, xAI, OpenRouter, Together | ❌ | Use a direct key or a gateway-supported provider above |
| JEV / TEV classifiers | ❌ | Our own models, no batch endpoint |
| Run with only audio / WER / CER metrics | ❌ | No LLM calls to batch |

Both the UI and the API enforce this list. The UI disables the checkbox with the reason; the API returns HTTP 400.

---

## 13. Billing and usage

### 13.1 How the discount is applied

Each successful row writes one usage event with:
- `product_section = "call_import_evaluations"`
- context includes `evaluation_id`, `call_import_id`, and **`billing_tier`**:
  - **`batch`** for LiteLLM transports (OpenAI, Azure, Bedrock, Mistral, xAI, …) and **direct Anthropic / Gemini AI Studio** native batch — `rate_multiplier_for_context` returns **`0.5`** on the sync rate card in `models.json`.
  - **`openrouter_batch`** for OpenRouter — no second 0.5×. Use OpenRouter's reported **`usage.cost`** when present, else the **`:batch`** catalog rate for the model.

`compute_cost` multiplies token lines by the multiplier above. Audio/TTS costs are untouched (they don't occur in the judge step).

### 13.2 Cached tokens

OpenAI `prompt_tokens` and Gemini `promptTokenCount` **already include** cached tokens. `batch_usage_snapshot` subtracts cached tokens from prompt tokens before pricing, so cached input isn't billed twice. Anthropic reports them separately, so nothing to subtract.

### 13.3 Reasoning tokens

`gpt-5*`, `o*` and Gemini Pro/thinking models produce reasoning tokens. Pricing uses `reasoning_per_1m` from `app/config/models.json`. We added it for `gemini-2.5-pro` ($10/M), `gemini-3-pro-preview` and `gemini-3.1-pro-preview` ($12/M), which were previously priced at $0.

### 13.4 Call count in Usage

Batching is **one file**, not one call. Usage still shows **one call per row** (277 rows → 277 calls) because each row is a separate model request inside the batch, with its own tokens.

### 13.5 Worked example (real data)

| | Batch run `1dc28062` | Sync run `a15ec58f` (partial) |
| --- | --- | --- |
| Model | `gpt-5-nano` | `gpt-5-nano` |
| Calls in Usage | 277 | 75 |
| Prompt / completion / reasoning tokens | 264,927 / 196,620 / 189,952 | 62,309 / 45,079 / 43,648 |
| Cost | 46,076 µUSD ≈ **₹4.27** | 21,146 µUSD ≈ ₹1.96 |
| Same tokens at sync price | 92,152 µUSD ≈ **₹8.54** | — |

- Batch vs **same tokens at sync price**: ₹4.27 vs ₹8.54 → **exactly 50%**.
- Batch vs "sync run scaled from 75 → 277 calls" (₹7.24) → 41%. That gap is **not** a pricing bug: the partial sync run used ~15% fewer tokens per call, so linear scaling understates the full sync cost.

**Rule of thumb for comparisons:** compare the batch cost against **2 × the batch cost** (same tokens), or run a full sync on the same rows.

### 13.6 Filtering in Usage

The breakdown and summary APIs accept `inference_mode=sync`, `batch_any` (all provider batch APIs), `batch` (LiteLLM batch only), or `openrouter_batch`. Legacy `billing_tier=batch|sync` still works (`batch` = LiteLLM only; `sync` excludes both batch tiers).

Model breakdown rows split by tier (`inference_mode` on each row). Evaluation **run** rows show a badge from usage (or the run’s `inference_mode` when usage is not flushed yet).

Usage page: **More filters → Inference** pills; badges on evaluation runs, models, and usage-kind drill-down.

---

## 14. Batch transports (LiteLLM, OpenRouter, native, gateway)

LiteLLM is our core for **live** calls and for **batch** on the providers listed in [LiteLLM `/batches` supported providers](https://docs.litellm.ai/docs/batches#supported-providers) (OpenAI, Azure, Vertex, Bedrock, Mistral, vLLM, xAI, etc.). In-process we call `litellm.create_file` and `litellm.create_batch` with the customer's API key — **not** `litellm.batch_completion` (that fans out live calls at full price).

| Piece | Role |
| --- | --- |
| `batch_provider.py` LiteLLM path | Upload OpenAI-shaped JSONL, poll, download output via `file_content` (direct keys) |
| `batch_provider.py` OpenRouter path | `POST /api/v1/batches` with inline requests; poll + results download |
| `batch_provider.py` native path | Direct **httpx** to Anthropic Messages Batches and Gemini AI Studio `batchGenerateContent` (§9.2–9.3) |
| `batch_provider.py` gateway path | When `resolve_effective_routing` is **bifrost** or **litellm_proxy**: Bifrost `POST /openai/v1/files` + `/v1/batches` with `provider` routing, or LiteLLM Proxy via `custom_llm_provider=litellm_proxy` |
| `batch_schema.py` | Same judge prompts as sync; gateway batch uses **OpenAI-shaped** JSONL for Anthropic/Google rows |

**OpenRouter** is separate because LiteLLM does not yet expose `custom_llm_provider=openrouter` for `create_batch`. OpenRouter's Batch API uses the **base** model slug; `:batch` in `models.json` is the pricing catalog entry only.

**Anthropic** and **Gemini AI Studio** use native batch HTTP for **direct** credentials; the **gateway** path uses Bifrost/LiteLLM Proxy batch instead (OpenAI-shaped upload). Vertex batch remains the LiteLLM Google path for Vertex credentials, not the `google` app provider.

**Gateway-managed credentials** (`__bifrost_gateway_managed__`) resolve through `resolve_batch_credentials`: virtual key / master key + gateway `api_base`, same auth headers as live `apply_llm_gateway`. Pricing stays `billing_tier=batch` (0.5× on the sync rate card).

---

## 15. Scale design (15k – 50k rows)

| Concern | What we do |
| --- | --- |
| 50,000 parked rows each scheduling a submit | 5-second Redis dedupe per evaluation |
| Parallel submits | 15-minute Redis lock per evaluation + "active job exists" check |
| Per-row commits during seal | Batched: commit every 500 rows per shard (the plan pass still commits per row — see §20) |
| Memory when building JSONL | Each line goes straight to a temp file on disk; only one open chunk at a time; OpenAI upload streams from disk |
| Memory when reading rows | Paged 100 rows at a time, per shard |
| Ingest writes | Per shard, pages of 500 ids, flush every 200 writes, row locks |
| Overlapping Beat ticks | Redis lease (10 min) + atomic SQL claim |
| Detail page polling 50k-row runs | `batch_jobs` list loads only summary columns (`load_only`), never `row_ids` / prompt snapshots |
| List page polling | Parked-row count (a cross-shard count) only computed on the **single-evaluation** endpoint, not the list |
| Frontend 3-second polls for 24 hours | Polling slows to **30 seconds** while the run is only waiting on the provider |
| Fair-dispatch stalling after parking | Self-reschedules in 1 s while pending rows remain |

**Known memory hotspots.** They are acceptable at current chunk sizes but worth watching. Full numbers are in §17.1.
- Anthropic sends all requests inline in one JSON body, so a full chunk is held in memory (several copies) during submit.
- Gemini resumable upload reads the whole chunk file into memory.
- Output files from all three providers are downloaded fully into memory before parsing.

---

## 16. UI

| Surface | What users see |
| --- | --- |
| **Run evaluation modal** | Checkbox "Use provider batch inference — about half the token price, results usually within a few hours, up to 24 hours." Disabled with reason when not eligible. Resets to unchecked every time the modal opens. |
| **Evaluations list (import detail)** | Small **Batch** pill next to the status of batch runs. |
| **Evaluation detail → Batch inference panel** | Before submit: "X of N rows lined up" plus an explanation of what it's waiting for. After submit: one card per latest chunk: chunk #, model, status (Running at provider / Scored / Failed…), `succeeded/total scored · failed`, "Tried N times", short error. Hidden on terminal runs with no jobs. |
| **Retry failed modal** | Same batch checkbox; defaults on for batch runs; disabled with reason if the chosen retry LLM isn't eligible. |
| **Re-run metrics / single-row retry** | Always live. |
| **Rows table** | Parked rows show as pending until their batch result lands. Reserved keys `_batch` / `_batch_sync` are hidden from metric columns. |

Polling: normal cadence while rows are still transcribing; **30 s** once only provider jobs are outstanding.

---

## 17. Infra and configuration

| Item | Value | Where |
| --- | --- | --- |
| Beat entry | `poll-eval-batch-jobs` → task `poll_eval_batch_jobs`, every **120 s** | `app/workers/config.py` |
| Celery queue | `eval-control` for `submit_eval_batch` and `poll_eval_batch_jobs` | `app/workers/config.py` task routes |
| Worker that runs batch tasks | `worker-imports` container: queues `platform-imports, import-control, imports, diarization, eval-control, evaluations`, **thread pool, concurrency 12** (one process, 12 threads sharing memory) | `docker-compose.yml` |
| Existing queues still used | Evaluations, audio metrics, imports/transcription workers (unchanged) | — |
| DB migrations | `122_eval_batch_jobs` (catalog), `123_eval_batch_job_metric_ids` | `app/migrations/` |
| Temp files | `/tmp/eval-batch-*.jsonl` (Python `tempfile`, honours `$TMPDIR`) on the worker running `submit_eval_batch`; deleted after upload. Real disk, not RAM — see §17.1 | `JsonlChunkSpool` |
| Outbound network | Workers on `eval-control` need HTTPS egress to `api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com` | — |
| HTTP client | `httpx`, 120 s timeout per request, no retries inside the client (retries happen on the next poll / submit) | `batch_provider.py` |
| Pricing config | `reasoning_per_1m` for Gemini Pro models | `app/config/models.json` |
| Feature flag | None. Opt-in per run via `inference_mode` (default `sync`). | — |

**Deploy checklist:**
1. Run migrations 122 and 123.
2. Restart Beat so the new schedule entry is loaded.
3. Make sure at least one worker consumes `eval-control`.
4. Confirm egress to the three provider hosts from that worker.
5. Give that worker enough ephemeral disk for temp chunk files (≥ 2 GB is comfortable, see §17.1) and keep `/tmp` on disk, not on a memory-backed volume.

### 17.1 Where batch data lives: memory, disk, database, Redis, provider

Short version: **request files are built on local disk**, **responses are downloaded into memory**, **only small bookkeeping goes into Postgres and Redis**, and **the provider keeps its own copy of the files**.

#### The picture

```mermaid
flowchart LR
  SHARD[("Shard Postgres\neval rows + transcripts")] -->|"100 rows per page\n(in memory)"| BUILD["Build one JSONL line\n(in memory, one at a time)"]
  BUILD -->|"append"| DISK[["Temp file on worker disk\n/tmp/eval-batch-*.jsonl\n≤ 10k rows / 150 MB"]]
  DISK -->|"OpenAI: streamed\nAnthropic / Gemini: read fully into RAM"| PROV[("Provider storage\n(customer's account)")]
  DISK -.->|"deleted right after upload"| GONE["(gone)"]
  PROV -->|"download whole output\ninto RAM"| PARSE["Parse + index by custom_id\n(in memory)"]
  PARSE -->|"500 rows per page,\ncommit every 200"| SHARD
  PARSE --> CAT[("Catalog Postgres\neval_batch_jobs")]
  PARSE --> REDIS[("Redis\nlocks + usage claim keys")]
```

#### Stage by stage

| Stage | Memory (RAM) | Disk | Notes |
| --- | --- | --- | --- |
| Read parked rows | ~100 eval rows + their source rows (transcripts, raw columns) at a time | — | Paged by id, per shard. SQLAlchemy keeps only rows still referenced. |
| Plan pass | One prompt at a time, thrown away | — | Builds the prompt only to decide if the row has something to send. |
| Build JSONL | One line at a time + list of row ids in the open chunk (≤ 10k UUIDs, < 1 MB) + set of rows already covered by this attempt | **Temp file**, grows up to 150 MB | `JsonlChunkSpool`. Line bodies go straight to disk. |
| Submit — **OpenAI** | Small (httpx streams the multipart upload from the open file handle) | Temp file read from disk | Best case. |
| Submit — **Anthropic** | **Whole chunk several times over**: the file bytes, every line parsed into Python dicts, then httpx serialises them back into one JSON body. Estimate **4–6× the chunk size** at peak. | Temp file read once | Anthropic's API takes requests inline; there is no file upload. |
| Submit — **Gemini** | **Whole chunk once** (file bytes sent as the upload body). About 1–2× the chunk size. | Temp file read once | Resumable upload, but we send it in one piece. |
| After upload | Freed | **Temp file deleted** (`os.unlink` in a `finally`) | Also deleted if the upload fails. |
| Poll | Tiny (one status JSON) | — | — |
| Download output | **Whole output file** as bytes (OpenAI also downloads the error file) | — (never written to disk) | `httpx` reads the full body. |
| Parse + index | Decoded text + list of lines + one parsed record per row (keeps the model's answer text and usage). Estimate **3–4× the output size** at peak. | — | One bad line only fails that row. |
| Write results | 500 rows loaded per page, up to 200 prepared writes waiting to flush | — | Row locks, per shard. |

#### Rough sizes

These are estimates from the 277-row `gpt-5-nano` run (~950 prompt tokens per row), not hard limits.

| What | Per row | 10,000-row chunk |
| --- | --- | --- |
| Request line (prompt + transcript + schema, JSON-encoded) | ~5 KB | ~50 MB on disk |
| Output line (model answer + provider metadata) | ~1–3 KB | ~10–30 MB downloaded |
| Peak RAM, OpenAI submit | — | a few MB |
| Peak RAM, Gemini submit | — | ~50–100 MB |
| Peak RAM, Anthropic submit | — | ~200–300 MB |
| Peak RAM, ingest | — | ~40–120 MB |

The 150 MB byte cap only kicks in when transcripts are long (roughly 15 KB+ per line, i.e. ~3,500+ prompt tokens per row). At the cap, Anthropic submit could briefly need **~0.6–0.9 GB**.

#### Concurrency (why per-task numbers add up)

- All batch tasks run inside `worker-imports`, which is **one process with 12 threads**. Every thread shares the same RAM and the same `/tmp`.
- **Same evaluation:** only one submit at a time (Redis lock `eval:batch_submit:{id}`).
- **Same job:** only one poll/ingest at a time (Redis lease + atomic SQL claim).
- **Different evaluations** can submit at the same time on different threads.
- **One poll tick** handles up to 25 due jobs **one after another**, so it holds at most one downloaded output at a time. Beat fires every 120 s, so if a tick runs longer, the next tick runs on another thread in parallel.
- **Worst case disk:** 12 threads × (one closed 150 MB chunk + one new chunk being started) ≈ **1.8 GB**. In practice it is one chunk per evaluation that is submitting right now.

#### Disk details

- Files are created with Python `tempfile.NamedTemporaryFile(prefix="eval-batch-", suffix=".jsonl", delete=False)` in `$TMPDIR` (default `/tmp`).
- `docker-compose.yml` does not mount `/tmp` as `tmpfs` and sets no memory limit on `worker-imports`. So `/tmp` is the **container's own writable filesystem on the host disk**, not RAM. On Kubernetes (manifests are not in this repo), the default is the same: pod ephemeral storage on the node's disk.
  - If an environment mounts `/tmp` as `tmpfs` or a memory-backed `emptyDir`, these files would count against the pod's memory limit instead. Avoid that, or point `TMPDIR` at a disk volume.
- Normal exit and Python exceptions always delete the file.
- A **hard kill** (OOM kill, `SIGKILL`, node loss) can leave an orphan `eval-batch-*.jsonl` until the container is recreated. Nothing reads these files again; the recovery sweep rebuilds the chunk from the database.
- To check on a worker: `ls -lh /tmp/eval-batch-*.jsonl`. Outside an active submit, this should be empty.

#### What we persist (and what we don't)

| Store | What | Size | Lifetime |
| --- | --- | --- | --- |
| **Catalog Postgres** `eval_batch_jobs` | One row per chunk: provider ids, status, counters, `metric_ids`, **`row_ids`** (≤ 10k UUID strings), the bucket's system prompt, one response schema | ~0.4 MB for a full 10k-row chunk (mostly `row_ids`) | Until the evaluation is deleted (`ON DELETE CASCADE`) |
| **Shard Postgres** eval rows | `_batch` progress in `metric_scores` (a few hundred bytes per row) | Small | Removed when the row finishes |
| **Shard Postgres** eval rows | Final scores, same as sync | Same as sync | Same as sync |
| **Redis** | Submit lock, submit dedupe, poll lease | A handful of tiny keys | 5 s – 15 min |
| **Redis** | Usage claim key per row per job (`eval:batch_usage:…`) | ~300–450 bytes each → ~15–25 MB for a 50k-row run (estimate) | **14 days** |
| **Our disk** | Temp JSONL chunk | ≤ 150 MB per active submit | Deleted right after upload |
| **Our memory** | Downloaded output, parsed lines | See table above | Freed when ingest returns |
| **Not stored by us** | Raw request JSONL, raw provider output files | — | We never write these to S3 or Postgres |

#### Provider side (customer's account)

We call providers with the customer's own key, so the files live in **their** provider account:

- **OpenAI:** the uploaded input file and the output/error files stay in the org's file storage until deleted. **We do not delete them today** (see §20).
- **Anthropic:** no input file. Anthropic keeps the batch and its results for a limited time on its side.
- **Gemini:** the uploaded input file is a Files API file, which Google removes automatically after a short retention window.

These files contain the same transcripts and prompts a live call would send, but they are **stored at the provider as files** rather than only processed in flight. Customers with strict data-retention rules should know this before turning batch on.

---

## 18. Operations runbook

### Is my batch run stuck?

```sql
-- Evaluation flags
SELECT id, status, inference_mode, batch_collecting, total_rows, completed_rows, failed_rows, started_at
FROM call_import_evaluations WHERE id = '<eval_id>';

-- Provider jobs
SELECT chunk_index, attempt, provider, model, status, total_rows, succeeded_rows, failed_rows,
       provider_batch_id, submitted_at, next_poll_at, completed_at, left(error_message, 300)
FROM eval_batch_jobs WHERE evaluation_id = '<eval_id>' ORDER BY attempt, chunk_index;
```

```sql
-- On each shard: parked vs still-working rows
SELECT status,
       CASE WHEN celery_task_id = 'batch-wait' THEN 'parked'
            WHEN celery_task_id IS NULL THEN 'none' ELSE 'task' END AS kind,
       count(*)
FROM call_import_evaluation_rows WHERE evaluation_id = '<eval_id>'
GROUP BY 1, 2;
```

| What you see | Meaning | What to do |
| --- | --- | --- |
| No jobs, rows `pending` + `task` | Still transcribing / diarising | Wait; check transcription workers |
| No jobs, all rows parked, `batch_collecting = true` | Submit didn't fire | Check `eval-control` worker; Beat will retry within 2 min |
| Job `submitted` / `in_progress`, `next_poll_at` in the past | Poller not running | Check Beat and `eval-control` worker |
| Job `in_progress` with "Failed to download batch output" | Download problem | Auto-retries on next poll |
| Job `failed` with Gemini "Precondition check failed" | Free-tier Google project | Customer must enable billing; then start a new run |
| Job `failed` with "Batch inference needs a direct … API key" or gateway not configured | Unsupported provider for gateway batch, or gateway URL missing | Use a gateway-batch provider, configure LLM gateway, or add a direct key |
| Job `expired` | Provider didn't finish in 24 h | Auto-resubmits once; then rows fail |

### Logs to grep

```bash
docker logs efficientai_beat 2>&1 | rg 'poll_eval_batch'
docker logs efficientai_worker 2>&1 | rg 'submit_eval_batch|batch poll|batch cancel|eval_batch'
```

### Check the discount was applied

```sql
SELECT context->>'billing_tier' AS tier, model, SUM(call_count) AS calls,
       SUM(prompt_tokens) AS prompt, SUM(completion_tokens) AS completion,
       SUM(reasoning_tokens) AS reasoning, SUM(total_cost_micro_usd) AS cost_micro
FROM llm_usage_daily
WHERE context->>'evaluation_id' = '<eval_id>'
GROUP BY 1, 2;
```

`tier = batch` → priced at 0.5×.

---

## 19. Testing

| Area | Where |
| --- | --- |
| JSONL shape for all 3 providers, Gemini schema sanitiser, Anthropic closed schema | `tests/test_services/test_evaluation/test_batch_inference.py` |
| Output parsing out of order, partial failures, malformed lines | same |
| Chunk spool rotation at row / byte limits | same |
| Bucket fold, seal, idempotent repeat | same |
| Batch eligibility (Together, JEV, Azure override rejected) | same |
| Multi-line JSONL downloads for OpenAI, Anthropic, Gemini | same |
| Download failure is an error, not an empty result | same |
| Cached-token pricing at the batch rate | same |
| Default `inference_mode` is `sync` | same |
| Frontend poll cadence | `frontend/src/pages/callImports/evaluationBulkOperation.test.ts` |

Run:

```bash
.venv/bin/python -m pytest tests/test_services/test_evaluation/test_batch_inference.py -q
cd frontend && npm run test -- --run evaluationBulkOperation.test.ts && npm run build
```

Live verification so far: OpenAI `gpt-5-nano`, 277 rows, 1 chunk, 277/277 scored, 50% pricing confirmed. Gemini blocked by free-tier key (expected).

**GA staging matrix (required before merge to `main`):**

| Provider | Suggested model | Rows | Pass criteria |
| --- | --- | --- | --- |
| OpenAI | `gpt-5-nano` or `gpt-4o` | ≥100 | All rows scored; Usage `billing_tier=batch`; ~50% token cost vs sync on same rows |
| Anthropic | `claude-sonnet-4-*` or `claude-3-5-haiku-*` | ≥50 | Structured JSON scores; batch panel shows completed job |
| Google (paid AI Studio) | `gemini-2.5-flash` | ≥50 | No `FAILED_PRECONDITION`; scores ingested |

**Ship-audit fixes (Dec 2026):**

- Partial ingest on provider `expired` / `cancelled` / `failed` when `output_file_id`, `error_file_id`, or `results_url` is present (OpenAI charges for completed lines; we ingest instead of discarding).
- Poll the provider through the **25h** local window (aligned with stale sweep) instead of expiring locally at 24h without a final poll.
- Bulk batch **retry** calls `cancel_evaluation_batches` before resetting rows; ingest aborts when the job is `cancelled`.
- Bulk batch retry resets `evaluation.started_at` for a fresh `MAX_BATCH_ATTEMPTS` wave.
- Row API `batch_waiting`; list/detail batch phase badges; `EvalRowStatusBadge` / `EvaluationStatusBadge`.

---

## 20. Known limitations and follow-ups

| # | Limitation | Impact | Possible follow-up |
| --- | --- | --- | --- |
| 1 | Submit waits for **every** row to finish local work | One slow transcription delays the whole batch | Submit partial waves after a timeout |
| 2 | Usage page has no batch/sync toggle | Must use API or SQL to split spend | Add a filter chip on `Usage.tsx` |
| 3 | Anthropic submit and Gemini upload hold a chunk in memory | Anthropic ~4–6× chunk size, Gemini ~1–2× (§17.1) | Stream the Gemini upload; for Anthropic, lower the byte cap per chunk |
| 4 | Output download held in memory | ~3–4× output size per ingest | Stream the download to a temp file and parse line by line |
| 5 | UI gateway check only works when a specific credential is pinned | Org-default gateway keys are caught by API (HTTP 400), not by the checkbox | Expose default-credential routing to the UI |
| 6 | Anthropic and paid-tier Gemini not yet verified live | Adapter paths are unit-tested only | Run GA staging matrix (§19) before merge |
| 7 | ~~No per-row "waiting for batch" badge~~ | **Fixed:** `batch_waiting` on row API + `EvalRowStatusBadge` | — |
| 8 | Azure OpenAI Batch not supported | Azure customers stay on sync | Add Azure adapter (needs deployment + endpoint) |
| 9 | Plan pass commits once per row per bucket | 50k rows × buckets commits before submit; slower submit, more DB load | Batch these commits like the seal pass (every 500) |
| 10 | We never delete OpenAI input/output files | Files pile up in the customer's OpenAI storage | Delete the input and output files after a successful ingest |
| 11 | A hard-killed worker can leave a temp chunk file | Up to 150 MB of disk until the container is recreated | Sweep `/tmp/eval-batch-*.jsonl` older than 1 h on worker start |

**Post-GA backlog (tracked, not blocking):** items 1–5, 8–11 above; Usage UI `billing_tier` filter (M6); Redis-down usage idempotency hardening (M7); optional dedicated `eval-control` worker (M8); Gemini `responseJsonSchema` revisit (M9).

---

## 21. FAQ

**Is batch the default now?** No. Default is `sync`. Batch only when the user ticks the box (or a bulk retry on a batch run keeps it on).

**Does batch change scores?** It shouldn't. Same prompt builder, same schema rules, same parser, same model settings (temperature, sampling, thinking config). Differences are within normal model nondeterminism.

**How long does it take?** Usually minutes to a few hours. Providers guarantee within 24 hours. A 277-row OpenAI run finished in minutes.

**Why do I see 277 calls in Usage if it was one batch?** Each row is still a separate model request with its own tokens. The batch is a delivery mechanism, not a merged prompt.

**What if one row fails inside the batch?** Only that row fails. Others are scored normally. Use **Retry failed** (batch or live).

**What if the provider job fails completely?** We retry once automatically (2 attempts per wave). After that, rows fail with a clear message and you can retry.

**Can I mix models?** Yes. Each `(provider, model, config, credential)` becomes its own bucket and its own batch file. All must be batch-eligible.

**What happens if I cancel?** We cancel the provider jobs, so the provider stops processing. Rows still parked are marked cancelled.

**Why not OpenRouter `:batch` models?** Those are cheaper **live** endpoints, not an async Batch API. You can still use them on the normal sync path.

---

## 22. File map (for code review)

```
app/
  migrations/122_eval_batch_jobs.py            # columns + eval_batch_jobs table
  migrations/123_eval_batch_job_metric_ids.py
  models/database.py                            # EvalBatchJob model
  models/schemas.py                             # inference_mode on create + retry requests
  services/evaluation/
    batch_schema.py                             # JSONL lines, schemas, parsing, chunking, poll cadence, fold
    batch_provider.py                           # OpenAI / Anthropic / Gemini HTTP + credential resolve
    batch_runs.py                               # validate, park, submit, poll, ingest, cancel, recover
  services/call_imports/
    evaluation_create.py                        # create-time validation
    bulk_ops.py                                 # cancel ordering, retry wave (batch or sync)
    import_teardown.py                          # cancel provider batches before deleting rows
  api/v1/routes/call_import_evaluations/
    evaluation_retry.py                         # retry inference_mode + validation
    _shared.py                                  # batch_jobs + batch_queued_rows in responses
    evaluation_read.py
  api/v1/routes/org_usage.py                    # billing_tier filter
  services/usage/pricing.py                     # 0.5x multiplier
  workers/
    config.py                                   # Beat schedule + queue routing
    tasks/poll_eval_batch_jobs.py               # submit_eval_batch, poll_eval_batch_jobs
    tasks/evaluate_call_import_row.py           # park after computed metrics
    tasks/evaluate_call_import_row_audio.py     # park after audio metrics
    tasks/sweep_stale_evaluations.py            # 25h / 48h batch grace
    concurrency/eval_dispatch.py                # park without a worker slot
    concurrency/fair_dispatch.py                # self-reschedule after parked turns
  config/models.json                            # Gemini Pro reasoning pricing

frontend/src/pages/callImports/
  batchInferenceEligibility.ts                  # shared eligibility rules
  components/importDetail/ImportRunEvaluationModal.tsx
  components/evalDetail/EvaluationRetryRerunModals.tsx
  hooks/useEvalRetryMutations.ts
  api/callImportsApi.ts
  CallImportEvaluationDetail.tsx                # BatchInferencePanel
  components/ImportEvaluationsTab.tsx           # Batch pill
  evaluationBulkOperation.ts                    # 30s provider-wait polling
  metricScoresMeta.ts                           # hide _batch / _batch_sync

tests/test_services/test_evaluation/test_batch_inference.py
```
