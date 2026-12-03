# AWS deploy (development) - runbook

Region `ap-southeast-2`, account `825651620822`, ECS cluster `hubbly-dev` (Fargate).
Only the `development` branch is deployed, on every push. `main` is never touched.

```
GitHub push (development)
  -> tests -> docker build -> ECR (tag = commit SHA)
  -> register task definitions -> update ECS services -> wait -> verify
```

| ECS service            | Image   | Command                                   | Size          | Load balancer |
|------------------------|---------|-------------------------------------------|---------------|---------------|
| `hubbly-dev-api`       | backend | default (uvicorn, port 8000)              | 1 vCPU / 2 GB | yes (8000)    |
| `hubbly-dev-worker-uploads` | backend | celery `-Q uploads -P threads -c 20` | 2 vCPU / 4 GB | no            |
| `hubbly-dev-worker-general` | backend | celery `-Q default,sync -c 2`        | 0.5 vCPU / 1 GB | no          |
| `hubbly-dev-beat`      | backend | celery beat (EXACTLY ONE)                 | 0.25 vCPU / 0.5 GB | no       |
| `hubbly-dev-web`       | frontend | node server.js (port 3000)               | 0.5 vCPU / 1 GB | yes (3000)  |

`UPLOAD_TOTAL_SLOTS` (20) must equal worker-uploads tasks x its `-c` (1 x 20).

## 1. GitHub variables (not secrets)
Settings > Secrets and variables > Actions > **Variables**.

Backend repo: `FRONTEND_URL` (https://app.dev.DOMAIN), `API_URL` (https://api.dev.DOMAIN/api/v1),
`R2_ACCOUNT_ID`, `R2_BUCKET_NAME`, `SMTP_USERNAME`.

Frontend repo: `NEXT_PUBLIC_API_URL` (same as `API_URL`), `NEXT_PUBLIC_APP_URL` (same as
`FRONTEND_URL`), and optional `NEXT_PUBLIC_APP_NAME`, `NEXT_PUBLIC_SUPPORT_EMAIL`,
`NEXT_PUBLIC_MAX_VIDEO_MB`, `NEXT_PUBLIC_MAX_IMAGE_MB`.

Secrets (both repos): `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (environment `dev`, only the
development branch). The app secrets stay in AWS Secrets Manager (`hubbly/dev/backend`).

## 2. Security groups (default VPC)
| Group | Inbound |
|-------|---------|
| `hubbly-dev-alb-sg` | 80 and 443 from anywhere |
| `hubbly-dev-api-sg` | 8000 from `hubbly-dev-alb-sg` |
| `hubbly-dev-web-sg` | 3000 from `hubbly-dev-alb-sg` |
| `hubbly-dev-worker-sg` | nothing |
| `hubbly-dev-redis-sg` | 6379 from `hubbly-dev-api-sg` and `hubbly-dev-worker-sg` |

## 3. Domain and certificate
ACM (region ap-southeast-2) > Request certificate > `api.dev.DOMAIN` and `app.dev.DOMAIN`, DNS
validation. Add the CNAME records ACM shows, wait for "Issued".

## 4. Load balancer
- Target groups (type IP, protocol HTTP): `hubbly-dev-api-tg` port 8000, health check
  `/health/live`; `hubbly-dev-web-tg` port 3000, health check `/`. Deregistration delay 30 s.
- Application Load Balancer `hubbly-dev-alb`, internet-facing, default VPC, 2+ subnets,
  `hubbly-dev-alb-sg`. Attributes: **idle timeout 120 s**.
- Listener 80: redirect to 443. Listener 443: ACM certificate, default action fixed 404;
  rules: host `api.dev.DOMAIN` -> api-tg, host `app.dev.DOMAIN` -> web-tg.
- DNS: `api.dev` and `app.dev` CNAME (or Route 53 alias) -> the ALB DNS name.

## 5. First deploy and the services
1. Push to `development` (or re-run the workflow). The first run registers the task
   definitions and prints a warning for each service that does not exist yet.
2. ECS > cluster `hubbly-dev` > Services > Create, once per service in the table:
   - Compute: Launch type FARGATE, platform version LATEST.
   - Task definition: family `hubbly-dev-...`, latest revision. Service name = the family name.
   - Desired tasks: 1.
   - Deployment: rolling update. api, workers, web: min healthy 100%, max 200%.
     **beat: min healthy 0%, max 100%** (never two Beats at the same time).
     Turn on the deployment circuit breaker with rollback.
   - Networking: default VPC, all subnets, **public IP ON** (no NAT, saves money),
     security group: api-sg / web-sg / worker-sg as above.
   - Load balancing (api and web only): existing ALB, the matching target group.
3. Push again; now every service is updated by the workflow.

## 6. Other settings
- Google Cloud (each user's own OAuth client): add the redirect URI
  `https://api.dev.DOMAIN/api/v1/youtube/callback`.
- `REDIS_URL` in the secret must match the cache: `rediss://` if in-transit encryption is on.
- `DATABASE_URL`: Supabase Transaction pooler (port 6543), ideally in the same region.
- Tables: the api creates them at startup (`DB_AUTO_CREATE_TABLES=true`). Other services
  have it off.

## Rollback
ECS > service > Update > pick the previous task definition revision. The circuit breaker also
rolls back by itself when new tasks never become healthy; the workflow then fails with
"Rolled back?".

## Not verified yet
Docker builds, the workflows themselves (they need a real run on GitHub), Fargate network
speed for 20 parallel uploads, and the Valkey version with Celery.
