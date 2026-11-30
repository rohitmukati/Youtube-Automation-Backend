# Running the backend with Docker

One image (`Dockerfile`), five containers (`docker-compose.yml`): `api`, `worker-uploads`,
`worker-general`, `beat`, `redis`. The database (Supabase) and R2 stay outside; their keys
come from `.env`.

## First time

1. Stop anything already using these: the `uvicorn` / `celery` terminals, and a Redis container
   named `hubbly-redis` is fine to keep (compose Redis is not published on the host).
2. Make sure `.env` exists in this folder (DATABASE_URL, JWT_SECRET_KEY, R2 and Google keys...).
   Docker Compose reads `$` in values as a variable: wrap a value that contains `$` in single
   quotes, or write `$$`.
3. Start everything:

```bash
docker compose build         # builds the image once (a few minutes the first time)
docker compose up -d
docker compose ps            # all "running" / "healthy"
docker compose logs -f api   # follow one service (Ctrl+C leaves it running)
```

API: http://localhost:8000  (docs at /docs, health at /health/live and /health/ready)

## Every day

```bash
docker compose up -d          # start
docker compose down           # stop everything
docker compose restart api    # restart one service
docker compose logs -f worker-uploads worker-general beat
docker compose build && docker compose up -d   # after changing the code
```

If the build stops with a network timeout (`Read timed out`), just run `docker compose build`
again: the packages already downloaded are kept and it continues from there.

## Settings that matter

| Where | Setting | Meaning |
|---|---|---|
| `.env` | `UPLOAD_TOTAL_SLOTS` | uploads running at once = `worker-uploads` containers x `UPLOAD_WORKER_CONCURRENCY` |
| `.env` | `UPLOAD_WORKER_CONCURRENCY` | threads per upload worker (default 4 here, 20 in production) |
| `.env` | `GENERAL_WORKER_CONCURRENCY` | threads of the general worker (default 2) |
| `.env` | `API_WORKERS` | uvicorn processes of the API (default 1) |

More upload capacity: `docker compose up -d --scale worker-uploads=3`, and set
`UPLOAD_TOTAL_SLOTS` = 3 x `UPLOAD_WORKER_CONCURRENCY`. Never scale `beat`.

## Database migrations

`docker compose run --rm migrate` runs `alembic upgrade head`. In development the app
creates missing tables itself (`DB_AUTO_CREATE_TABLES`); in production set it to `false`
and run the migration on every deploy.

## Redis

Redis 7 is required (Celery's driver needs Redis 6.2 or newer). Redis in compose keeps no
data on disk on purpose: the database is the source of truth, Redis only carries
messages, so losing it loses nothing permanent.

## Production (AWS)

The same image is used. Each container type is a separate service (ECS task / EC2 process)
with the same command as in `docker-compose.yml`; Redis becomes ElastiCache (Redis 7).
