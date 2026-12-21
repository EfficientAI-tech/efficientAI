# TDD: Langfuse historical import (migration)

**Status:** Implemented (Dec 2026)  
**Owner:** Platform / Observability  
**Repo:** efficientAI  
**Audience:** Platform engineers, SRE, solutions  
**Confluence:** [TDD: Langfuse historical import (migration)](https://efficientai.atlassian.net/wiki/spaces/ETD/pages/102236161/TDD+Langfuse+historical+import+migration) under [Voice Call Traces & Observability (Index)](https://efficientai.atlassian.net/wiki/spaces/ETD/pages/69959682). Mermaid blocks need the Mermaid macro.

**Purpose:** Explain, end to end, how EfficientAI copies historical Langfuse traces into a workspace: credentials, discovery, staged import at large volume, workers, storage, UI, and the real limits of the current design.

---

## 0. TL;DR

- This is a **pull** migration. EfficientAI does **not** receive live Langfuse webhooks. A user connects a Langfuse project, picks a time range, and we copy **observations** (Langfuse’s span/generation rows) into our existing ClickHouse trace tables.
- Control-plane state lives in **Postgres** (`integrations`, `langfuse_import_jobs`, `langfuse_import_windows`). Payload lives in **ClickHouse** (`call_traces`, `trace_observations`) with `source = langfuse`.
- The API only **discovers**, **creates the job**, and **enqueues** work. The long copy runs on Celery queue **`langfuse-import`**, consumed today by **`worker-traces`** (same process as OTLP ingest).
- Scale strategy: **newest-first time windows**, **hourly slices on dense days**, **cursor checkpoints after every page**, **Redis org lock**, **pause/resume**, **ClickHouse bulk inserts**, and an optional **blob export** path when discovery estimates **≥ 10 million** observations.
- First bottleneck is almost always **Langfuse read rate** (Cloud plan RPM, or self-hosted API/ClickHouse capacity), then **our ClickHouse insert + merge**, then **worker occupancy**. The UI is paginated so listing millions of imported traces does not load them all at once.
- There are two import paths: **Public API** and **blob export**. Self-hosted customers use the same API on **their** Langfuse URL. We do not import by connecting to Langfuse ClickHouse.
- Important current limits: **one import at a time per organization**, **60-minute Celery hard limit** on a single task run, **IO capped at 256 KB per field**, and **delete of a large import is sequential**.

---

## 1. Glossary

| Term | Meaning |
| --- | --- |
| **Langfuse project** | Customer’s observability project. Identified by `project_id` on the integration. |
| **Observation** | One Langfuse row: span, generation, tool, event, etc. This is the unit we page and store. |
| **Trace** | Group of observations that share a Langfuse `traceId`. We store one ClickHouse header per trace. |
| **Integration** | Encrypted Langfuse credentials on `integrations` (`platform = langfuse`). |
| **Import job** | One user-started copy of a time range (or blob prefix) into one workspace. Row in `langfuse_import_jobs`. |
| **Window** | A checkpointed slice of that range (usually one day, or one hour if the day is dense). Row in `langfuse_import_windows`. |
| **Cursor** | Langfuse v2 pagination token (or v1 page number) stored on the window so a restart continues mid-window. |
| **Discovery** | Pre-import probe: connection, API version, daily counts, ETA, recommended mode. Stored as JSON on the job. |
| **`include_io`** | If true, fetch and store observation `input` / `output`. If false, metadata only. |
| **Blob mode** | Read Langfuse export files (Parquet/JSONL/JSON/CSV, optional gzip) from the customer’s S3 bucket. |
| **Langfuse ClickHouse** | Langfuse’s own OLAP store for traces/observations/scores. Cloud: Langfuse-operated, not reachable by us. Self-hosted: customer-operated. |
| **Our ClickHouse** | EfficientAI store (`call_traces`, `trace_observations`). This is where the imported copy lives. |
| **`worker-traces`** | Celery worker that already handles queue `traces`. It also consumes `langfuse-import`. |

---

## 2. What the user does

1. **Settings → Integrations → Platform → Langfuse.** Save region/host, project id, secret key, optional public key. Create calls Langfuse `GET /api/public/projects` and rejects bad credentials.
2. **Observability → Calls → Langfuse → Import.** Pick credential, name, optional dataset label, time range, and import method (`api` or `blob`). API mode can include input/output bodies. Blob mode asks for bucket, prefix, and optional region/keys/endpoint.
3. **Discover.** API counts observations in the range and estimates ETA. UI shows a review step. For blob, that count is Langfuse volume, not files found in the bucket.
4. **Start.** API writes the job + windows, returns immediately, and enqueues `run_langfuse_import`.
5. **Watch.** Import list and detail poll while status is `pending` / `running` / `paused`. User can pause, resume, delete the job, or delete a single imported trace.
6. **Inspect.** Open a trace: observation tree without IO on the list payload; selecting one observation loads that span’s full attributes (including IO).

Imported traces stay in the Langfuse Calls view. They are tagged `source = langfuse` so they do not mix into live call-trace lists (`exclude_imported`).

---

## 3. Architecture

### 3.1 Two ClickHouse databases (do not mix them)

| Database | Owner | Role |
| --- | --- | --- |
| **Langfuse ClickHouse** | Langfuse Cloud, or the customer if self-hosted | Source of truth for their traces. We never write here. |
| **EfficientAI ClickHouse** | Us | Destination copy after import (`source = langfuse`). UI reads this, not Langfuse. |

Langfuse Cloud and self-hosted Langfuse both store traces in ClickHouse. We never query that database. Cloud customers call Langfuse Cloud’s API. Self-hosted customers call the same API on their own Langfuse URL.

### 3.2 Planes

| Plane | Store | Read | Write |
| --- | --- | --- | --- |
| UI | React | Calls our API only | Start / pause / resume / delete via API |
| Control | Postgres | API and worker read jobs, windows, credentials | API creates jobs; worker updates status, cursors, counters |
| Queue | Redis + Celery | Worker consumes `langfuse-import` | API enqueues; worker takes/releases org lock |
| Source | Langfuse Public API (Cloud host or self-hosted URL) | API discover; worker pages observations | None. We do not write back to Langfuse |
| Source | Customer S3 blob export | Worker reads manifests and files | None |
| Source | Langfuse ClickHouse | Langfuse API reads it internally. We do **not** query it | None |
| Data | Our ClickHouse | API lists/opens imported traces | Worker bulk-inserts headers and observations |

The browser talks only to FastAPI. The long copy is a worker job. Postgres holds job state. Our ClickHouse holds the payload.

Self-hosted Langfuse uses the same Public API on the customer’s URL. It is not a separate import protocol.

```mermaid
flowchart TB
  subgraph cloud["Langfuse Cloud"]
    CAPI[Cloud Public API]
    CCH[(Cloud ClickHouse hidden)]
    CBlob[(Cloud blob export S3)]
    CAPI -->|Langfuse reads internally| CCH
  end

  subgraph selfhost["Self-hosted Langfuse"]
    SURL[Customer pastes Langfuse URL]
    SAPI[Self-hosted Public API]
    SCH[(Customer Langfuse ClickHouse)]
    SBlob[(Customer blob export S3)]
    SURL --> SAPI
    SAPI -->|Langfuse reads internally| SCH
  end

  subgraph ours["EfficientAI"]
    UI[React UI]
    API[FastAPI /api/v1/langfuse]
    PG[(Postgres jobs + windows)]
    Redis[(Redis / Celery)]
    WT[worker-traces]
    CH[(Our ClickHouse call_traces + trace_observations)]
  end

  UI -->|HTTP read/write jobs| API
  API -->|WRITE job + windows| PG
  API -->|READ credential + job| PG
  API -->|READ discover Cloud host or self-hosted URL| CAPI
  API -->|READ discover Cloud host or self-hosted URL| SAPI
  API -->|WRITE enqueue import| Redis
  Redis -->|deliver job| WT
  WT -->|READ/WRITE job status + cursor| PG
  WT -->|READ/WRITE org lock| Redis
  WT -->|READ API mode Cloud| CAPI
  WT -->|READ API mode self-hosted URL| SAPI
  WT -->|READ blob mode| CBlob
  WT -->|READ blob mode| SBlob
  WT -->|WRITE bulk insert copy| CH
  API -->|READ list / detail / observation| CH
```

**Read vs write, in one pass**

| Step | Who | Read | Write |
| --- | --- | --- | --- |
| Discover | API | Cloud API **or** self-hosted Langfuse URL; integration row | None, except the HTTP response |
| Start import | API | Integration + discovery | Postgres job/windows, Redis queue |
| Copy | Worker | Cloud/self-hosted API **or** blob files; job/window rows | Our ClickHouse; Postgres cursor/counters |
| Watch / inspect | API | Postgres job; our ClickHouse traces | None |

### 3.3 Ways to get Langfuse data

| Path | Who can use it | What we read | Best for |
| --- | --- | --- | --- |
| **Public API** | Cloud host or self-hosted URL | `/api/public/v2/observations` (v1 fallback), metrics for discovery | Default import for any customer with API keys |
| **Blob export** | Cloud Pro+Teams / Enterprise, and self-hosted | Manifests + Parquet/JSONL/JSON/CSV in the customer bucket | Very large history, after Langfuse has exported files |

```mermaid
flowchart LR
  subgraph cloud["Langfuse Cloud"]
    CAPI[Public API]
    CBlob[Blob export]
    CCH[(Langfuse Cloud ClickHouse hidden)]
    CAPI --> CCH
  end

  subgraph selfhost["Self-hosted Langfuse"]
    SAPI[Public API]
    SBlob[Blob export]
    SCH[(Customer ClickHouse)]
    SAPI --> SCH
  end

  CAPI --> Import[EfficientAI import]
  CBlob --> Import
  SAPI --> Import
  SBlob --> Import
  Import --> Ours[(Our ClickHouse)]
```

**Public API.** Cloud host or self-hosted URL. Langfuse reads its own ClickHouse and returns observation pages. We checkpoint cursors and write our ClickHouse.

**Blob export.** Langfuse writes `{prefix}{project-id}/manifests/` plus observation files to the customer bucket. We read those files. This avoids API page limits. It needs a finished export first. Hobby/Core Cloud cannot use blob export.

### 3.4 Services and processes

| Component | Role |
| --- | --- |
| **API** (`eai start` / Docker `app`) | Auth, integration CRUD, discover, start/pause/resume/delete, paginated reads |
| **`worker-traces`** | Docker: `eai worker --queues traces,langfuse-import --pool threads --concurrency 8`. Local `eai start-all` uses the same two queues. |
| **Redis** | Celery broker + per-org import lock |
| **Postgres** | Job/window state. Migrations **124**, **125**, **126** |
| **Our ClickHouse** | Required for durable import. Worker writes; API reads. If disabled, bulk writes return 0 and reads are empty |
| **Langfuse Cloud or self-hosted** | Source of truth. We read Public API or blob export. We do not open Langfuse ClickHouse |
| **Blob / S3** | Only for blob mode |

There is **no dedicated Langfuse worker image**. Import shares the traces worker. A long import occupies worker threads that also serve OTLP ingest.

### 3.5 Code map

| Area | Path |
| --- | --- |
| HTTP API | `app/api/v1/routes/langfuse.py` |
| Integration create/test | `app/api/v1/routes/integrations.py` |
| Client, discovery, windows, import, map, store | `app/services/langfuse/` |
| Celery task | `app/workers/tasks/langfuse_tasks.py` |
| Queue name | `app/workers/config.py` → `LANGFUSE_IMPORT_QUEUE = "langfuse-import"` |
| Postgres models | `LangfuseImportJob`, `LangfuseImportWindow` |
| ClickHouse DDL | `app/services/clickhouse/schema.py` |
| UI | `frontend/src/pages/langfuse/*`, `Integrations.tsx`, `LangfuseIntegrationForm.tsx` |

---

## 4. Credentials

Langfuse is stored as a normal `integrations` row:

- `platform = langfuse`
- `api_key` = secret key (encrypted)
- `public_key` = optional (used if Bearer auth returns 401; then the client retries HTTP Basic `public:secret`)
- `api_base_url` = host (EU/US/JP/HIPAA presets, or self-hosted)
- `settings.project_id`, `settings.region`

Hosts:

| Region | Host |
| --- | --- |
| EU | `https://cloud.langfuse.com` |
| US | `https://us.cloud.langfuse.com` |
| JP | `https://jp.cloud.langfuse.com` |
| HIPAA | `https://hipaa.cloud.langfuse.com` |
| Self-hosted | user-supplied URL |

The UI lists Langfuse with other platform credentials (logo + Observability badge). Backend still treats it as its own platform, not a voice vendor.

Self-hosted uses the same form: paste the Langfuse URL and project keys. That URL is the Langfuse API, not a ClickHouse address.

---

## 5. End-to-end import flow

### 5.1 Discover (`POST /api/v1/langfuse/discover`)

Runs **synchronously on the API** (not the worker):

1. Test connection and probe observations API: try **v2** (`/api/public/v2/observations`); on 404 fall back to **v1**.
2. If v2, query `/api/public/v2/metrics` for daily observation counts and total cost (`row_limit` 1000).
3. Fetch a small sample page (`SAMPLE_PAGE_LIMIT = 20`) for preview.
4. Estimate pages and ETA from plan RPM (UI currently always sends plan `pro`).
5. Recommend `blob` when `observation_count >= 10_000_000`, else `api`. The UI does not auto-switch the method.

If metrics fail, discovery still succeeds, but `observation_count` may fall back to the sample size. Treat that count as a lower bound.

### 5.2 Start (`POST /api/v1/langfuse/imports`)

1. Re-run discovery for the same range.
2. Insert `langfuse_import_jobs` (`status = pending`, `created_by_user_id` from the signed-in user).
3. If `mode = api`, slice the range into windows and insert `langfuse_import_windows`.
4. `run_langfuse_import_task.delay(job_id)`.
5. Return the job. Copying has **not** finished yet.

Default range if the client omits start: **2020-01-01**. Default end: now.

### 5.3 Worker (`run_langfuse_import`)

API mode:

```mermaid
sequenceDiagram
  participant API
  participant Redis
  participant Worker as worker-traces
  participant LF as Langfuse Public API
  participant PG as Postgres
  participant CH as Our ClickHouse

  API->>PG: WRITE job + windows
  API->>Redis: WRITE enqueue run_langfuse_import
  Worker->>Redis: WRITE lock langfuse:import:org
  loop each pending window newest first
    Worker->>PG: WRITE window running
    loop pages until cursor empty
      Worker->>LF: READ observations page
      Worker->>CH: WRITE headers + observations
      Worker->>PG: WRITE cursor + counters
    end
    Worker->>PG: WRITE window completed
  end
  Worker->>PG: WRITE job completed
  Worker->>Redis: WRITE release lock
```

Blob mode skips Langfuse paging. The worker **reads** S3 manifests/files and **writes** the same ClickHouse tables.

Task settings:

| Setting | Value |
| --- | --- |
| Queue | `langfuse-import` |
| `max_retries` | 30 |
| Soft time limit | 55 minutes |
| Hard time limit | 60 minutes |
| Org lock TTL | 15 minutes |
| Lock miss | retry after 15 seconds |

If another job for the **same organization** holds the lock, this task retries. Different orgs can import in parallel, subject to worker concurrency.

### 5.4 Pause / resume / delete

| Action | Behavior |
| --- | --- |
| Pause | Job `status = paused`. Worker notices on the next page (or next blob manifest) and stops. Window cursor is already saved. |
| Resume | Job `pending`, `last_error` cleared, task enqueued again. Windows in `pending`, `failed`, `paused`, or `running` are eligible. |
| Delete job | If still active, mark `cancelled`, delete ClickHouse traces for that `import_job_id`, then delete the Postgres job (windows cascade). |
| Delete one trace | Allowed only if `source = langfuse`. Original Langfuse project is unchanged. |

---

## 6. How we handle millions of rows

The design assumes a project can have **millions of observations**. We never load the full range into API memory.

### 6.1 Windowing

`slice_windows()` walks the range **day by day**:

- If discovery produced daily counts, **empty days are skipped**.
- A day with **fewer than 50,000** observations becomes **one window**.
- A day with **50,000 or more** is split into **hourly** windows.
- Windows are stored and processed **newest first**, so recent traces appear in the UI first.

Each window is an independent checkpoint. A crash loses at most the in-flight page, not the whole job.

### 6.2 Paging and cursors

| API | Page size | Checkpoint |
| --- | --- | --- |
| Observations **v2** | up to **1000** | opaque `cursor` on the window |
| Observations **v1** | up to **100** | page number stored in `cursor` |

After every successful page the worker:

1. Maps rows → trace headers + observation spans  
2. Inserts ClickHouse in chunks of **2000** rows (`CLICKHOUSE_FLUSH_ROWS`)  
3. Increments `observations_written` / `traces_written` / `window.rows_written`  
4. Saves the next cursor and commits Postgres  

That is the durability contract: **ClickHouse write, then cursor commit**. A retry may re-insert the last page; ReplacingMergeTree collapses duplicates by key.

### 6.3 Rate limits

Langfuse HTTP **429** becomes `LangfuseRateLimitError`. The window goes back to `pending`, the cursor stays, and Celery retries after `Retry-After` (minimum 1s). Discovery ETA uses plan RPM:

| Plan | Requests / minute (our table) |
| --- | --- |
| hobby | 30 |
| core | 100 |
| pro | 1000 |
| enterprise | 1000 |
| self-hosted | 1000 in our ETA table only. Real limit is whatever the customer sized |

ETA formula today: `ceil(observation_count / 1000) / rpm` minutes. That is **API-page time only**. It ignores ClickHouse write time, IO payload size, and 429 backoff. Use it as a lower bound.

Rough API-only lower bound at **pro** (1000 req/min, 1000 rows/page):

| Observations | Pages | API-only lower bound |
| --- | --- | --- |
| 100,000 | 100 | ~0.1 min |
| 1,000,000 | 1,000 | ~1 min |
| 10,000,000 | 10,000 | ~10 min |

Real wall clock is higher. Hobby (30 rpm) is ~33× slower on the API alone.

### 6.4 Blob path (very large projects)

When discovery sees **≥ 10 million** observations it recommends **blob**. The user still chooses the method. Blob setup asks for bucket, prefix, and optional region/keys/endpoint.

The worker then:

1. Lists manifests at `{prefix}/manifests/*.json` and `{prefix}/{project-id}/manifests/*.json` (Langfuse’s real layout)
2. Fails the job if no manifests are found
3. Skips manifests already recorded in `discovery.processed_manifests`
4. Reads observation files (Parquet, JSONL, JSON, or CSV; `.gz` supported)
5. Keeps rows whose `start_time` falls in the job range
6. Writes ClickHouse in batches of 1000 rows
7. Records the manifest as processed
8. Fails if manifests existed but no observation rows matched the range

This path avoids Langfuse read-API rate limits. It depends on the customer having produced a Langfuse export first. Bucket secrets are stored on the job and redacted in API responses.

### 6.5 ClickHouse write shape

Imported data reuses live-trace tables:

- `call_traces` — `ReplacingMergeTree(updated_at)`, partition by month of `started_at`, order `(workspace_id, started_at, trace_uuid)`
- `trace_observations` — `ReplacingMergeTree(received_at)`, order `(workspace_id, trace_uuid, span_id)`

Header fields that matter for import:

- `source = langfuse`
- `provider_platform = langfuse`
- `external_trace_id` = Langfuse trace id
- `import_job_id` = our job UUID
- `status = closed`, `tier = component`
- `component_aggregates` JSON: trace name, user, session, tags, models, root IO preview

Trace UUID is **deterministic**: `uuid5(namespace, "{project_id}:{langfuse_trace_id}")`. Re-importing the same project/trace updates the same header key.

### 6.6 Read path at scale

| UI | Page size | Backend |
| --- | --- | --- |
| Import jobs | 20 | Postgres `skip`/`limit`, `ilike` search, `{ items, total }` |
| Traces in a job | 15 | ClickHouse list, default API limit 50 (max 200), search/environment filters |
| Observation tree | 40 (client) | Full span list for **one** trace, IO stripped |
| Selected observation | 1 | `GET .../observations/{span_id}` with full attributes |

List enrichment loads observation spans **only** when `component_aggregates.trace_name` is missing. Environment filter values come from a distinct ClickHouse query for that import, not from scanning the current page.

Polling is conditional: imports list and detail refresh only while a job is in flight.

### 6.7 What “done” means for a million-row job

A job is `completed` when every API window is completed, or blob manifests are processed and at least one observation row matched the range. Users can open traces **while an API job is still running**; newest windows land first. Counters on the job are progress, not a guarantee that every Langfuse row in the range was copied (see limitations).

---

## 7. Mapping Langfuse → EfficientAI

Each observation becomes one span:

- `span_id` = Langfuse observation id  
- `parent_span_id` = parent observation id  
- `kind` / name from Langfuse type and name  
- timestamps → unix nano  
- `level = ERROR` → span status ERROR, else OK  

Attributes kept for the UI include Langfuse ids, session, user, tags, environment, prompt, metadata, model (`gen_ai.request.model`), usage, and cost.

If `include_io` is true, `input` and `output` are stored as strings. Each field is capped at **256 KB** (`IO_INLINE_LIMIT_BYTES`). Truncation sets `langfuse.input_truncated` / `langfuse.output_truncated`.

If `include_io` is false, the worker requests only:

`core,basic,time,model,usage,metrics,trace_context`

That import is smaller and faster, and trace detail will not show prompt/completion text.

Blob mode copies whatever fields Langfuse exported. The `include_io` checkbox applies to API import only.

---

## 8. HTTP API (workspace-scoped)

All routes require API key + org/workspace context.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/langfuse/discover` | Probe project and range |
| POST | `/api/v1/langfuse/imports` | Create job and enqueue worker |
| GET | `/api/v1/langfuse/imports` | Paginated job list |
| GET | `/api/v1/langfuse/imports/{id}` | Job detail + `created_by_email` |
| POST | `/api/v1/langfuse/imports/{id}/pause` | Pause |
| POST | `/api/v1/langfuse/imports/{id}/resume` | Resume + requeue |
| DELETE | `/api/v1/langfuse/imports/{id}` | Cancel + delete imported traces |
| GET | `/api/v1/langfuse/imports/{id}/traces` | Paginated traces + environments |
| GET | `/api/v1/langfuse/traces` | Paginated traces (optional job filter) |
| GET | `/api/v1/langfuse/traces/{id}` | Trace + spans without IO |
| GET | `/api/v1/langfuse/traces/{id}/observations/{span_id}` | One observation with IO |
| DELETE | `/api/v1/langfuse/traces/{id}` | Delete one imported trace |

Job statuses: `pending`, `running`, `paused`, `completed`, `failed`, `cancelled`.

---

## 9. Postgres schema (control plane)

**`langfuse_import_jobs`:** org, workspace, integration, name, dataset, creator, mode, status, include_io, range, blob prefix, discovery JSONB, counters, errors, timestamps.

**`langfuse_import_windows`:** job id, start/end, cursor, status, rows_written, last_error.

Indexes: jobs by `(organization_id, created_at DESC)`; windows by `(job_id, window_start DESC)`.

These tables stay small relative to observation volume. Millions of rows belong in ClickHouse, not Postgres.

---

## 10. Operations

### 10.1 Required to import

1. ClickHouse reachable from API **and** `worker-traces`
2. Redis broker up
3. `worker-traces` consuming **`langfuse-import`** (and usually `traces`)
4. Valid Langfuse integration
5. Migrations 124–126 applied

If the API accepts a job but the worker is down, the job stays `pending` until a consumer appears.

### 10.2 Local vs Docker

| Environment | Who runs the import |
| --- | --- |
| `eai start-all` | `[WORKER-TRACES]` subprocess, queues `traces,langfuse-import` |
| Docker Compose | service `worker-traces`, concurrency 8, same queues |
| Production | Scale `worker-traces` replicas; watch queue depth and ClickHouse |

### 10.3 Failure handling

| Failure | What happens |
| --- | --- |
| Langfuse 429 | Window `pending`, Celery retry with backoff |
| Langfuse 4xx/5xx or bug | Window `failed`, `last_error` set, task raises |
| Integration deleted mid-job | Job `failed` |
| Worker killed | Cursor on last committed page; resume or requeue continues |
| Pause | Cooperative stop between pages |

There is **no automatic sweeper** that requeues stuck `running` jobs after a worker crash. Resume (or enqueue again) is the recovery path.

---

## 11. Limitations (read before promising SLAs)

These are current product/engineering limits, not theoretical ClickHouse limits.

### 11.1 Throughput and concurrency

1. **One active import per organization.** Redis lock key is org-scoped. A second job waits and retries.
2. **One Celery task walks windows sequentially.** We do not fan out windows across many workers.
3. **Shared worker with live traces.** A multi-hour import can delay OTLP ingest if concurrency is low.
4. **Celery hard limit is 60 minutes.** A large API import can hit the limit even with checkpoints. Resume continues from windows/cursors, but the job will not finish in one task invocation. Lock TTL is 15 minutes, shorter than the task limit; a long run can lose the lock while still working.
5. **Discovery ETA is optimistic** and the UI always assumes the **pro** plan.

### 11.2 Source API

6. **Langfuse rate limits dominate.** Hobby/core plans make million-row API imports slow.
7. **v1 fallback is 10× chattier** (100 rows/page vs 1000).
8. **Metrics `row_limit` is 1000 days.** Very long ranges can under-count daily volume and skip/split windows poorly.
9. **If metrics are unavailable, discovery count can collapse to the 20-row sample.**
10. **Import is historical only.** New Langfuse traces after `range_end` are not tailed.

### 11.3 Data fidelity

11. **IO is optional and capped at 256 KB per field.** Larger payloads are truncated.
12. **A trace split across pages can get a partial header.** Mapping groups only the current page, then upserts the header. `span_count`, models, and root IO on the header may reflect the last page, not the full trace. Observation rows themselves still accumulate by `span_id`.
13. **`traces_written` can over-count** for the same reason: each page adds the number of traces in that page.
14. **Header `span_count` is UInt32.** Extremely wide traces are not a practical issue today, but the column is not unbounded.
15. **No S3 offload of imported spans.** Unlike some live-trace paths, imported IO stays in ClickHouse `attributes`.

### 11.4 Blob mode

16. **Blob import needs a finished Langfuse export.** Without manifests in the customer bucket, the job fails. It does not fall back to the Observations API.
17. **Pause during blob** is checked per manifest, not per row batch.
18. **GCS/Azure native APIs are not wired.** Use S3 or an S3-compatible endpoint.
19. **Blob bucket keys are stored on the job discovery JSON.** API responses redact them, but they are not encrypted like the Langfuse secret key.

### 11.5 Reads, delete, and safety

20. **Trace list search is substring match** on external id, UUID, and `component_aggregates` JSON. Fine for interactive use; not a full-text index.
21. **Deleting a large import lists traces 200 at a time and deletes one by one.** Millions of traces make delete slow and API-bound.
22. **ClickHouse disabled:** writes no-op (return 0). A job can appear to progress without durable rows.
23. **Secrets:** Langfuse secret key is encrypted. Public key is stored on the integration row as provided.
24. **Import does not write back to Langfuse** and does not delete customer data there.
25. **Live Calls UI excludes imported sources.** Langfuse data is only in the Langfuse Calls view.

### 11.6 Product gaps (honest)

26. No incremental “sync since last import” job. A new range is a new job.
27. No per-window parallelism, no dedicated `langfuse-import` worker pool.
28. Failed jobs are not auto-retried except for 429.
29. Dataset is a label on the job; it is not a separate ClickHouse database.

---

## 12. Capacity notes for solutions / SRE

Use this as a planning sketch, then measure.

There are two Langfuse deployments, and they scale differently. In both cases the **destination** is our ClickHouse. Only the **source read** changes.

### 12.1 Langfuse Cloud

Cloud ClickHouse is operated by Langfuse. We cannot query it. Scale is gated by **plan rate limits** and blob-export availability.

| Cloud plan | Public API | Blob export | Practical import path |
| --- | --- | --- | --- |
| Hobby | ~30 req/min | No | API only. Fine for small ranges. Millions of rows will be slow |
| Core | ~100 req/min | No | API only. Prefer `include_io` off for large ranges |
| Pro | ~1000 req/min | Needs Teams add-on | API for most jobs. Blob if history is huge and export exists |
| Enterprise | ~1000 req/min | Yes | API or blob. Blob is better above ~10M observations |

Cloud scaling notes:

- We cannot add Langfuse ClickHouse replicas. If API is slow, the options are wait, turn IO off, upgrade plan, or switch to blob.
- 429s are expected. The worker checkpoints and retries.
- Discovery ETA uses our plan table and currently always assumes **pro**.

### 12.2 Self-hosted Langfuse

Self-hosted Langfuse still stores traces in **the customer’s ClickHouse**. We still read through **their Public API** (or blob export if they enabled it). Their ClickHouse size matters because every API page is a query against it.

| Self-hosted setup | What limits import | What to ask the customer |
| --- | --- | --- |
| Small single-node ClickHouse | API latency, CPU, disk | Can their Langfuse stay healthy while we page 1000-row IO payloads? |
| Larger ClickHouse, read replica / `CLICKHOUSE_READ_ONLY_URL` | Usually better API reads | Prefer API reads on the read-only endpoint so ingest is not starved |
| Blob export enabled | S3 read throughput, our ClickHouse writes | Best path for multi-million-row history |

Self-hosted scaling notes:

- Our ETA table treats self-hosted like 1000 req/min. That is a guess. A small VM can be much slower; a well-sized cluster can be faster.
- Import load hits **their** Langfuse web/API and ClickHouse. Agree a window, or use blob export so we read S3 instead of their live API.
- Network: our worker must reach their Langfuse host (and their S3 if blob). VPN / allowlist is an ops prerequisite.
- We do not ask for ClickHouse credentials. Self-hosted import uses their Langfuse URL and project keys.

### 12.3 Our side (same for Cloud and self-hosted)

**Primary bottleneck order as volume grows**

1. Source read: Cloud RPM, or self-hosted API/ClickHouse, or blob download  
2. Worker wall clock vs 60-minute task limit (need resume or a higher limit)  
3. Our ClickHouse insert rate and later merges (`FINAL` reads)  
4. Disk for IO-heavy attributes  
5. Delete/list cost on huge imports  

**When to prefer blob**

- Discovery count ≥ 10M, or  
- Cloud plan is hobby/core, or  
- Self-hosted API cannot take a long page storm, or  
- The customer already exports Langfuse to object storage  

**When to turn IO off**

- User only needs structure, latency, model, tokens, cost  
- Storage or source bandwidth is the constraint  

**Worker sizing**

- Keep `worker-traces` concurrency high enough that one import thread does not starve live ingest  
- Prefer a dedicated queue consumer in production if Langfuse imports become common  
- Watch Redis lock retries: they mean a second import is waiting on the same org  

**Our ClickHouse**

- Same cluster as call traces. Imported volume adds to `call_traces` / `trace_observations` monthly partitions  
- List queries use `FINAL`; large workspaces pay merge-read cost. Pagination keeps each request bounded  
- This cluster is independent of Langfuse Cloud or the customer’s Langfuse ClickHouse  

---

## 13. Security and tenancy

- Jobs and traces are filtered by `organization_id` and `workspace_id`.
- Langfuse calls use the workspace integration’s decrypted secret.
- Blob access key and secret are stored on the job and redacted in API responses.
- Import records `created_by_user_id`; detail API resolves `created_by_email`. The imports **list UI** does not show email or job id.
- Deleting an import removes **our copy** only.

---

## 14. Tests

| File | Covers |
| --- | --- |
| `tests/test_services/test_langfuse_import.py` | Mapping, window slicing, blob parse, snake_case blob rows, manifest prefixes |
| `tests/test_services/test_langfuse_client.py` | Client/auth/paging |
| `tests/test_api/test_langfuse_routes.py` | Discover/import routes, created-by, pagination |

---

## 15. Suggested follow-ups (not built)

These would matter before we promise multi-million-row SLAs:

1. Raise or remove the 60-minute task limit; refresh the org lock while the job runs; requeue leftover `running` jobs on worker start.  
2. Parallelize windows with a per-org concurrency cap.  
3. Dedicated `langfuse-import` worker so imports cannot stall live traces.  
4. Merge trace headers across pages (correct `span_count` and aggregates).  
5. Bulk ClickHouse delete by `import_job_id` instead of per-trace delete.  
6. Store the customer’s real Langfuse plan (or measured self-hosted rate) for ETA.  
7. Optional incremental sync after the first historical import.

---

## 16. One-page mental model

**Connect** a Langfuse project (Cloud or self-hosted URL) → **discover** volume through the Public API → **slice** the range into checkpointed windows → **worker reads** Langfuse API pages or blob export files → **map** observations to spans → **worker writes** our ClickHouse → **API reads** our ClickHouse → **UI** lists jobs and traces in pages.

Langfuse’s own ClickHouse stays on their side. We import through the Langfuse API or blob export. Self-hosted customers use the same API on their own URL.

Millions of rows are safe only because we **never** pull the whole project in one request: we page, checkpoint, and write in batches. The remaining risk is operational (Cloud RPM or self-hosted capacity, task time limit, shared worker, delete cost), not “the API tried to load everything into memory.”
