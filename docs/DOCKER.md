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


Sab commands backend folder me chalao (jahan docker-compose.yml hai). Services 5 hain: redis, api, worker-uploads, worker-general, beat.

Kaun sa kis liye
Service	Kaam
api	FastAPI backend, port 8000 par frontend ki requests lete hain
worker-uploads	YouTube par videos upload karta hai (slots yahin hain)
worker-general	Analytics Sync, comments aur baaki background kaam
beat	Timer: har 5 sec uploads dispatch, har 30 sec sweeper. Sirf ek hi chalna chahiye
redis	Celery ka message broker (queue)
Start
bash
docker compose up -d                  # sab 5 chalu (background me)
docker compose up -d --build          # code badla ho to image rebuild karke chalu
docker compose up -d api              # sirf api (redis apne aap saath chalta hai)
docker compose up -d redis            # sirf redis
docker compose up -d worker-uploads   # sirf upload worker
Status
bash
docker compose ps                     # kaun chal raha hai, kaun band/restart
docker compose top                    # har container ke andar ke process
docker stats                          # live CPU/memory (Ctrl+C se band)
curl http://localhost:8000/health/live   # api zinda hai ya nahi
docker compose exec redis redis-cli ping # Redis jawab "PONG" de to theek
Logs
bash
docker compose logs -f                        # sab ke logs live
docker compose logs -f --tail 100             # sab ke aakhri 100 lines, phir live
docker compose logs -f api                    # sirf backend
docker compose logs -f worker-uploads         # sirf upload worker
docker compose logs -f worker-general         # sirf sync/general worker
docker compose logs -f beat                   # sirf timer
docker compose logs -f redis                  # sirf redis
docker compose logs -f api worker-uploads     # do saath me
docker compose logs --since 10m worker-uploads  # pichle 10 minute ke
docker compose logs worker-uploads | grep -i "error\|EMAXCONN"   # error dhoondhna

Live logs se bahar aane ke liye Ctrl+C (container band nahi hota).

Stop / Restart
bash
docker compose stop                   # sab band (containers bache rehte hain)
docker compose stop worker-uploads    # sirf ek band
docker compose start                  # band kiye hue wapas chalu
docker compose restart                # sab restart
docker compose restart api            # sirf ek restart (.env badli ho to isse nahi, `up -d` se)
docker compose down                   # sab band + containers hata do (Redis ka queue data bhi jaata hai)

.env badalne ke baad docker compose up -d chalao, restart naye env nahi uthata.

Upload workers badhana
bash
docker compose up -d --scale worker-uploads=3

Tab UPLOAD_TOTAL_SLOTS = containers × UPLOAD_WORKER_CONCURRENCY rakho (jaise 3 × 20 = 60). beat kabhi scale nahi karna.

Kaam ki aur baatein
bash
docker compose build                  # sirf image banao
docker compose exec api bash          # api container ke andar shell
docker compose run --rm migrate       # DB migration (agar alembic chalana ho)
docker compose images                 # image aur size
docker system prune -f                # bekaar band containers/cache saaf (disk bharne par)