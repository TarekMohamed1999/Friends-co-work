# Installing Friends Co-worker (production)

For the person who sets up the server. About 30 minutes. **This package has not been built or started on a Docker host yet** (Sprint 1 had no Docker machine, design check S9). Expect the first install to be the test, and tell us what differs.

## You need

- A Linux server with Docker and the Compose plugin, at least 4 vCPU and 8 GB RAM.
- A DNS name for it (for example `cowork.friends.example`), with ports 80 and 443 open.
- The address of the ERP and a way for the server to reach it.
- An OpenRouter API key.

## Steps

1. Get the code onto the server and go to the `deploy` folder:

   ```bash
   git clone <repository> friends-coworker && cd friends-coworker/deploy
   ```

2. Create the settings file and fill it in (every line is explained inside):

   ```bash
   cp .env.example .env
   sed -i "s|^CW_SECRET_KEY=.*|CW_SECRET_KEY=$(openssl rand -base64 32)|" .env
   sed -i "s|^CW_DB_PASSWORD=.*|CW_DB_PASSWORD=$(openssl rand -hex 16)|" .env
   nano .env        # set CW_DOMAIN, CW_BOOTSTRAP_ERP_URL, CW_OPENROUTER_API_KEY, and (for the pricing agent) CW_PRICING_ERP_USER / CW_PRICING_ERP_PASSWORD, a read-only ERP account
   ```

   Keep a copy of `.env` somewhere safe. If `CW_SECRET_KEY` is lost, everyone has to sign in again and the model key has to be entered again.

3. Start everything. The first start builds the images and runs the database migrations:

   ```bash
   docker compose up -d --build
   docker compose ps          # every service should say "healthy"
   ```

4. Make the first administrator (an existing ERP user, for example `Administrator`):

   ```bash
   docker compose exec api python -m app.cli create-admin Administrator
   ```

5. Open `https://<CW_DOMAIN>`, sign in with that ERP user, and check **Admin → Health**: the database, Redis, worker, ERP and model provider should all show "Working".
6. **Admin → Model connections**: the OpenRouter connection from step 2 is already there. Refresh its catalogue, then pick a model for each agent on **Admin → Agents** and enable the agent.
7. **Admin → Users and access**: add the pilot users and grant them departments and agents.

The ERP address is read from `.env` until an administrator saves one through the settings API (`PATCH /api/v1/admin/settings`, key `erp.base_url`); there is no Settings page in the web app yet. Changing it signs everyone out.

## Private network (no public DNS name)

Caddy cannot get a public certificate for a private name. Add the line `tls internal` inside the site block of `Caddyfile`, rebuild (`docker compose up -d --build caddy`), then have each computer trust Caddy's root certificate once. Export it with:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./cowork-root.crt
```

## Everyday

| Task | Command (in `deploy/`) |
| --- | --- |
| Status | `docker compose ps` |
| Logs (JSON, ids only, no prompts or keys) | `docker compose logs -f api worker` |
| Upgrade | `git pull && docker compose up -d --build` (migrations run when the api starts; they only move forward, so try an upgrade on a copy first) |
| More workers | set `CW_WORKERS` in `.env`, then `docker compose up -d` |
| Stop | `docker compose down` (data stays in volumes) |

## Backups and restore

The `backup` service writes a database dump every night at 02:30 UTC into the `backups` volume and keeps the 14 newest. Uploaded files are temporary and are deleted by the retention job, so they are not backed up.

```bash
docker compose exec backup ls /backups                  # list dumps
docker compose cp backup:/backups/cw-2026-11-17.dump .  # copy one out (do this to keep copies off the server)
# restore (stops the app first):
docker compose stop api worker
docker compose exec -T postgres pg_restore -U cw -d cw --clean --if-exists < cw-2026-11-17.dump
docker compose start api worker
```

## Roll back

`docker compose down` stops the platform. It never changes ERP data except drafts that a person approved; those stay as ordinary ERP drafts. To go back to an earlier version, check out its commit, rebuild, and restore the matching database dump.

## Not in this package yet

- The optional observability stack (Langfuse traces, a GlitchTip server). Error reporting works if you point `CW_SENTRY_DSN` at an existing GlitchTip or Sentry and install the `observability` extra (`uv sync --extra observability`; in Docker, add `--extra observability` to both `uv sync` lines of `Dockerfile.api`).
- Email alerts. Alerts are banners for administrators for now.


## Inventory (embeddings)

The Inventory tab (M-70) stores passages with embeddings in Postgres, so the Postgres image must include the `vector` extension: the compose file uses `pgvector/pgvector:pg16` (a plain `postgres:16` volume keeps working: the migration runs `CREATE EXTENSION IF NOT EXISTS vector`, which needs this image). After the first start, the administrator opens Admin > Agents, switches on **Inventory indexer** (and the **Tender assistant**) with a model connection, and checks Admin > Settings for the embedding model (`openai/text-embedding-3-small`, 1536 dimensions). The embedding calls go through the same gateway as every model call: zero retention, caps and usage reporting apply.
