# TDD: Langfuse import and ClickHouse memory

**Status:** Implemented (Dec 2026)  
**Owner:** Platform / Observability  
**Repo:** efficientAI  
**Audience:** Platform engineers, SRE, solutions  
**Confluence:** [TDD: Langfuse import and ClickHouse memory](https://efficientai.atlassian.net/wiki/spaces/ETD/pages/103874569/TDD+Langfuse+import+and+ClickHouse+memory)  
**Companion:** [TDD: Langfuse historical import (migration)](https://efficientai.atlassian.net/wiki/spaces/ETD/pages/102236161/TDD+Langfuse+historical+import+migration) under [Voice Call Traces & Observability (Index)](https://efficientai.atlassian.net/wiki/spaces/ETD/pages/69959682). Mermaid blocks need the Mermaid macro.

This note answers one question: did the import fail because of how ClickHouse works, or because we put a lot of data into it?

---

## 1. Short answer

Both. The failure is ClickHouse running out of **working RAM**. The amount of RAM it needed was driven by **our payload and our queries**.

ClickHouse does hold the **current insert** in memory, then writes it to disk. It does **not** keep the imported history in memory waiting for a later flush. On this machine that write is usually a few milliseconds. After the write, the rows live on disk. RAM is used again when ClickHouse merges parts, fills caches, or answers a `SELECT` that decompresses columns.

Code **241 / `MEMORY_LIMIT_EXCEEDED`** means the ClickHouse process would pass `max_server_memory_usage`. On the laptop that cap is **3.22 GiB**. ClickHouse then kills one query. The query that dies can be a small `SELECT`, even if the memory was spent by an insert, a merge, or a cache.

---

## 2. What happened

A ~2 month Langfuse history was imported with input/output bodies into the same ClickHouse tables used by live calls.

| When | What the user saw | What ClickHouse did |
| --- | --- | --- |
| During the import | The job looked failed, with a raw 241 | Insert or read hit the 3.22 GiB cap |
| Later, opening Observability → Calls | `GET /api/v1/observability/calls-hub` returned 500 | A wide `call_traces FINAL` count was killed. RSS was **1.35–1.72 GiB**, cap **3.22 GiB** |
| Same period | Idle-trace sweep could fail the same way | Same wide `FINAL` read of `component_aggregates` |

The import later completed (about **636k observations** on that job). The Calls 500 happened after the data was already stored.

Local copy on 24 Dec 2026:

| Object | Rows | On disk | Uncompressed |
| --- | --- | --- | --- |
| `call_traces` | 97,973 | 12.6 MiB | 72 MiB |
| `trace_observations` | 1,144,085 | 233 MiB | 1.92 GiB |
| `trace_observations.attributes` | — | 183 MiB | **1.78 GiB** |

`attributes` is about 93% of the observation bytes. That column holds the imported input/output JSON. Disk is small because ClickHouse compresses it. A read that touches the column pays the uncompressed size.

---

## 3. ClickHouse design: memory, then disk

This is the part that decides whether we stay on ClickHouse.

### 3.1 Does ClickHouse keep traces in memory before writing them?

**Yes, for the insert that is in flight. No, for the stored history.**

Our tables are `ReplacingMergeTree`. Our client uses **synchronous inserts**: `async_insert = 0`. We do not turn on ClickHouse’s async insert buffer.

For one `INSERT`, ClickHouse does this, in order:

1. Receive the rows from the worker.
2. Build an **in-memory block**.
3. Sort by the table key, build the sparse index, compress each column.
4. Write a new **part** under `/var/lib/clickhouse`.
5. Acknowledge the `INSERT`.

Until step 5, that batch exists only in ClickHouse RAM (and in our worker, which already held the Langfuse page). After step 5, the batch is a part on disk. The next page does not wait for ClickHouse to “flush the table later”. There is no design where the whole import sits in RAM until the job ends.

Two durability details, so “written to disk” is precise:

- `fsync_after_insert = 0` on these tables (ClickHouse default). The `INSERT` returns after the part files are written to the OS. The kernel may still flush those pages to the physical disk afterwards. A crash in that window can lose the last insert. This is separate from the 241 error. 241 is a RAM cap, not a failed disk write.
- `async_insert` is off. If it were on, ClickHouse would buffer inserts in RAM and flush when the buffer hit about 10 MiB or 200 ms. We are not using that path.

### 3.2 How long does the disk write take?

Measured from `system.query_log` on this laptop, last 7 days, our own inserts:

| Table | Inserts | Typical batch | p50 | p90 | Slowest |
| --- | --- | --- | --- | --- | --- |
| `trace_observations` | 2,553 | ~250 rows, ~450 KiB | **5 ms** | **12 ms** | 905 ms |
| `call_traces` | 660 | ~90 rows, ~78 KiB | **16 ms** | **40 ms** | 541 ms |

That duration is the whole `INSERT`: receive, build the block, compress, write the part, acknowledge. It is not a background delay after the worker has moved on.

So the import is not failing because ClickHouse is slow to reach disk. A 250-row observation insert is usually done in under 20 ms. The failure is that several of these inserts, plus merges, plus reads, share one 3.22 GiB RAM budget.

Background merges are separate and later. ClickHouse combines small parts into larger ones on its own schedule. A merge reads existing parts into RAM and writes a new part. That work continues after the `INSERT` has already returned. At measurement time the tables had **9** `call_traces` parts and **18** `trace_observations` parts, and one merge was running.

### 3.3 Where RAM is used after the write

```mermaid
flowchart TD
  worker[Worker holds one Langfuse page] --> insert[INSERT]
  insert --> block[ClickHouse builds the block in RAM]
  block --> part[Part written to disk]
  part --> ack[INSERT returns in milliseconds]
  part --> merge[Background merge reads parts into RAM]
  select[SELECT] --> decompress[Decompress the columns the query asked for]
  cache[Mark cache and uncompressed cache] --> ram[Server RAM]
  block --> ram
  merge --> ram
  decompress --> ram
  ram -->|"would pass 3.22 GiB"| kill[Code 241]
```

After the part is on disk, ClickHouse still uses RAM for:

| Use | Why it exists | What grows it |
| --- | --- | --- |
| Insert block | Build and compress the current batch | Batch size and IO body size |
| Background merge | Compact parts | Many small inserts, large `attributes` |
| Caches | Avoid re-reading disk | Defaults on this server: mark cache **5 GiB**, uncompressed cache **8 GiB**. Those defaults are larger than the **3.22 GiB** process cap, so caches compete with inserts and queries for the same budget |
| `SELECT` | Decompress the columns named in the query | `FINAL`, wide columns, full-table counts |

`FINAL` is a ClickHouse feature for `ReplacingMergeTree`: collapse old row versions while reading. It is correct, and it is expensive. It is not required to count or list if we pick the latest row ourselves.

### 3.4 What is ClickHouse’s design, and what is ours?

| Question | Answer |
| --- | --- |
| Does ClickHouse put the insert in RAM before disk? | Yes. That is MergeTree. The batch is built in memory, then written as a part. |
| Does ClickHouse keep all imported traces in RAM? | No. After the `INSERT` returns, the history is on disk. This copy is **233 MiB** on disk for 1.14 million observations. |
| Is the disk write slow? | No. Typical observation insert here is **5–12 ms**. |
| Why did we still hit 241? | The server cap is 3.22 GiB. We stored large IO inline, wrote while the UI read with `FINAL`, and let several of those jobs share one process. |
| Can we make ClickHouse use zero RAM? | No. Inserts, merges, and reads always need a working set. We can only keep that working set small. |
| Is this a reason to leave ClickHouse? | No. Langfuse stores the same kind of data in ClickHouse. The on-disk size is fine. The open choice is whether prompt/completion bodies stay inside ClickHouse. |

Our side of the budget, before ClickHouse even sees the insert:

- One Observations API page is up to **1000** rows.
- With `include_io`, each of `input` and `output` can be **256 KB**, then `json.dumps` into `attributes`.
- The old flush was **2000** rows for every import.
- The Calls page counted traces by running a wide `FINAL` list three times.
- The import detail page polled that `FINAL` list while the job was writing.
- Only one import per organization was locked. Other orgs, and live OTLP, could write the same server.

Worst case, one IO page is hundreds of MB in the worker (1000 × two 256 KB fields). The seeded rows are much smaller, about 1.6 KB uncompressed per observation. The 256 KB cap is what a real customer prompt can hit.

`call_traces` is ordered by `(workspace_id, started_at, trace_uuid)`. The same Langfuse trace stored with two `started_at` values stays as two rows. Locally that is 97,906 langfuse rows and 58,712 distinct UUIDs. `FINAL` does not remove those. That is our schema, not a ClickHouse bug.

---

## 4. What we changed

The import still writes to the same tables. The write is smaller, a 241 is retried, and the Calls page no longer scans wide rows.

| Change | Behavior |
| --- | --- |
| IO flush **250** rows, metadata flush **2000** | `max_insert_block_size` matches the batch. Blob writes use the same split. |
| 241 is retryable | Window stays `pending`, cursor does not move, job stays `running`, message is `ClickHouse is busy, retrying import`. Celery retries after 20s. Replaying a page is safe for the same sort key. |
| Global import cap **2** | Redis slots `langfuse:import:global:{0,1}`. The per-org lock stays. |
| Import detail traces poll | Status still polls about every 4s. The traces table polls every 30s only while the job is active. |
| Calls list and count | Count with `uniqExact(trace_uuid)`. Page IDs with `LIMIT 1 BY trace_uuid`. Load wide columns only for that page. |
| Idle sweep | Six columns, no `FINAL`, `LIMIT 1 BY trace_uuid`. |

After the query change, Calls hub returned 200 with 15 of 36 live traces. The new count/list queries used about 8 MB of ClickHouse memory.

Celery does not reload with the API. Restart `start-all` so `worker-traces` picks up the idle-sweep SQL.

---

## 5. What is still true

- IO is still stored inline in `attributes`. A smaller flush shrinks the spike. It does not shrink the column a later read decompresses.
- Some reads still use `FINAL`: single-trace lookup, and `SELECT DISTINCT environment FROM call_traces FINAL`.
- Duplicate `trace_uuid` rows with different `started_at` are still stored.
- 241 can still happen if two IO imports, a merge, and a wide read overlap on 3.22 GiB. The import now retries. A list we have not narrowed can still 500.
- 3.22 GiB is this laptop’s container cap, not a production size. More RAM helps. It does not fix an unbounded `SELECT`.

---

## 6. Options

| Option | What it does | Use it when |
| --- | --- | --- |
| **A. Keep the current fix** | Smaller writes, retry, cap of 2, cheap list/count | This incident |
| **B. Size RAM and cap each query** | Real `max_server_memory_usage`. Per-query `max_memory_usage` so one `SELECT` cannot take the server | Any environment that imports history |
| **C. Default `include_io` off for large ranges** | Metadata in ClickHouse. Bodies only if the user asks | We want less RAM and disk before changing storage |
| **D. Move IO to S3** | ClickHouse keeps ids, times, model, cost, and a pointer. S3 holds input/output, like live `spans_s3_key` | Many customers import months of generations, and list RAM must stop tracking payload size |
| **E. Separate import tables or server** | Historical load does not merge with live parts | Live Calls latency must be isolated from backfill |
| **F. Leave ClickHouse** | Postgres or a search index for the imported copy | Only if live traces also leave ClickHouse |

---

## 7. Recommendation

Keep **A**. Do **B** wherever this runs for real.

Choose **C** or **D** next, as a storage decision:

- **C** if large imports can skip prompt/completion text.
- **D** if that text must be kept at multi-tenant scale. ClickHouse stays the index. S3 holds the bodies.

Do not leave ClickHouse to fix 241. The engine writes each insert to disk in milliseconds. The cap was RAM, and the RAM was spent on our IO column, `FINAL` reads, and a small server limit.

**E** isolates a backfill from live traffic. It does not shrink IO.

---

## 8. How to check this again

```sql
SELECT name, value
FROM system.settings
WHERE name IN ('async_insert', 'wait_for_async_insert');

SELECT name, value
FROM system.merge_tree_settings
WHERE name IN ('fsync_after_insert', 'fsync_part_directory');

SELECT metric, formatReadableSize(value)
FROM system.asynchronous_metrics
WHERE metric = 'MemoryResident';

SELECT
  query_kind,
  count(),
  quantile(0.5)(query_duration_ms) AS p50_ms,
  quantile(0.9)(query_duration_ms) AS p90_ms,
  max(query_duration_ms) AS max_ms
FROM system.query_log
WHERE type = 'QueryFinish'
  AND query_kind = 'Insert'
  AND event_time > now() - INTERVAL 1 DAY
GROUP BY query_kind;

SELECT event_time, memory_usage, substring(exception, 1, 240)
FROM system.query_log
WHERE type = 'ExceptionWhileProcessing' AND exception_code = 241
ORDER BY event_time DESC
LIMIT 20;
```

A healthy import under pressure stays `running`, shows `ClickHouse is busy, retrying import`, and keeps the same window cursor. A healthy Calls open returns `calls-hub` 200.
