# Upload pipeline (Celery + Redis)

## How one upload flows

1. **Browser -> R2 directly.** `POST /yt-channels/uploads` creates the upload and returns
   presigned part URLs. The browser PUTs the file parts straight to R2 (the API never sees
   the video bytes), then calls `POST /yt-channels/uploads/{id}/media/complete`.
   After a refresh, `GET /yt-channels/uploads/{id}/media` gives fresh URLs for missing parts.
2. **Complete** checks and joins the parts, marks the file READY and wakes the dispatcher.
3. **Dispatcher** (`hubbly.dispatch_uploads`, Beat every 5 s + on demand) picks the next
   waiting channels fairly and queues one `hubbly.upload_target` task per channel.
4. **Worker** streams the file from R2 to YouTube (resumable upload), saving progress in
   Postgres. The UI reads that progress from `GET /yt-channels/uploads/{id}`.
5. **One retry**: a temporary failure (network, YouTube 5xx, storage hiccup) retries the
   channel once after 30 s, resuming from the last confirmed byte. Permanent problems
   (reconnect needed, invalid details, quota) fail at once. The user can still press
   "Retry failed".

## Fairness rules (utils/yt_dispatch.py)

* At most `UPLOAD_TOTAL_SLOTS` uploads run at once (all workers together).
* One active upload per YouTube channel.
* At most `UPLOAD_PARALLEL_PER_JOB` channels of one video at the same time. When the fleet
  is mostly idle the cap grows: more than 50% of slots free -> `UPLOAD_PARALLEL_PER_JOB_MID`
  (6), more than 75% free -> `UPLOAD_PARALLEL_PER_JOB_HIGH` (8). Running uploads are never
  stopped; once the fleet fills up, new starts use the normal cap again.
* A user holds at most `max(UPLOAD_USER_MIN_SLOTS, total_slots // active_users)` slots
  (an upper bound, not a guarantee).
* Users take turns (round robin); a blocked target never blocks the ones behind it.

## What the UI gets per channel (`targets[]`)

| field | meaning |
|---|---|
| `status` | `pending`, `uploading`, `retrying`, `done`, `failed`, `cancelled` |
| `progress_percent`, `bytes_confirmed`, `bytes_total` | how much is uploaded |
| `attempts`, `max_attempts`, `next_attempt_at` | retry state |
| `queue_position` | place in the worker queue (1 = next), only while waiting |
| `waiting_reason` | `waiting_for_worker`, `channel_busy`, `job_limit`, `retry_scheduled`, `quota_wait`, `file_not_ready` |

Job level: `uploading_count`, `waiting_count`, `overall_percent`.

## Settings (.env)

```
REDIS_URL=redis://localhost:6379/0
UPLOAD_EXECUTION_MODE=celery        # default is inprocess (old behaviour)
UPLOAD_TOTAL_SLOTS=20               # = upload worker containers x their --concurrency
UPLOAD_PARALLEL_PER_JOB=4
UPLOAD_PARALLEL_PER_JOB_MID=6       # used while more than 50% of the slots are free
UPLOAD_PARALLEL_PER_JOB_HIGH=8      # used while more than 75% of the slots are free
UPLOAD_USER_MIN_SLOTS=4
```

With `UPLOAD_EXECUTION_MODE=inprocess` nothing changes: the API process uploads by itself.

## Run locally (three terminals, Redis running)

```
celery -A app.core.celery_app:celery_app worker -Q uploads -P threads -c 20 -l info -n uploads@%h
celery -A app.core.celery_app:celery_app worker -Q default -P threads -c 2  -l info -n default@%h
celery -A app.core.celery_app:celery_app beat -l info
```

`-P threads` works on Windows too. Run exactly ONE Beat. Keep the `default` worker separate
from the `uploads` worker so the dispatcher is never stuck behind long uploads.

## R2 bucket setup (needed for browser -> R2 uploads)

CORS (R2 dashboard -> bucket -> Settings -> CORS policy):

```json
[
  {
    "AllowedOrigins": ["http://localhost:3000", "https://YOUR-FRONTEND-DOMAIN"],
    "AllowedMethods": ["GET", "PUT", "HEAD"],
    "AllowedHeaders": ["*"],
    "ExposeHeaders": ["ETag"],
    "MaxAgeSeconds": 3600
  }
]
```

`ExposeHeaders: ETag` is required, otherwise the browser cannot read the part ETags.
Also add a lifecycle rule "Abort incomplete multipart uploads after 1 day".

## Failure behaviour

* Worker crash / deploy: the lease heartbeat stops, the sweeper (every 30 s) puts the
  channel back, another worker resumes from the confirmed byte.
* Worker shutdown (SIGTERM): running uploads stop at the next chunk and are re-queued.
* Duplicate or late Celery message: ignored, the database lease decides.
* Redis down: running uploads continue; new ones start when it is back.

## Live status (SSE)

`GET /yt-channels/uploads/{id}/events` keeps one connection open and pushes the full upload
detail (`event: snapshot`, same JSON as `GET /uploads/{id}`) every time something changed.
Other events: `done` (job finished, stream ends), `reconnect` (connect again), `error`
(`not_found`). A `: ping` comment is sent every 10 s so proxies keep the stream open.

* Workers/API publish a tiny wake-up message to Redis (`hubbly:jobev:<job_id>`) when a
  channel's progress or status changes. Each API process keeps ONE Redis subscription and
  wakes the streams of that job. The data itself always comes from Postgres.
* A stream reads the database at most once per second. A job that only waits costs nothing.
* Without Redis (or when it drops) streams check the database every 2.5 s, so it still works.
* Use `fetch` with the normal `Authorization` header (EventSource cannot send headers).
* Limits: 5 open streams per user per API process, a stream lasts at most 15 min (the
  browser reconnects by itself).
* ALB/Nginx: idle timeout must be above 15 s (default 60 s is fine); nginx needs no buffering
  (the response already sends `X-Accel-Buffering: no`).
* Streaming endpoints do not use `DbSession` (it would hold a pooled connection for the whole
  stream); they use `StreamUserId` and short sessions per read.

## Analytics sync limits

* A channel can be synced once every **3 hours** (`yt_analytics_sync_cooldown_seconds`). After a
  FAILED sync it may retry after 5 minutes. The single-channel button and "Sync all" use the
  same clock per channel: `POST /yt-analytics/accounts/{id}/sync` answers 429 `sync_cooldown`
  (with `Retry-After`); `POST /yt-analytics/sync-all` starts only the channels that are allowed
  and lists the others under `skipped` with `next_sync_allowed_at`.
* Sync status (`SyncStatusResponse`) has `can_sync` and `next_sync_allowed_at`; `is_stale` is true
  after 12 hours without a sync (the UI reminder).
* There is NO automatic sync except the first one right after a channel is connected.
* In celery mode syncs run on the `sync` queue:
  `celery -A app.core.celery_app:celery_app worker -Q sync -P threads -c 4 -l info -n sync@%h`
