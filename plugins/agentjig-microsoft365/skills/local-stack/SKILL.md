---
name: local-stack
description: Use when scaffolding, containerizing, running, or backing up a self-contained app on a Windows laptop or plant PC with no cloud, including Docker/Podman compose, Postgres, a Python FastAPI or Java Spring Boot service, a React/TypeScript UI, background workers, and Windows Task Scheduler. Defines the default project skeleton.
---

# Local self-contained stack

## Default skeleton (deviate only with an ADR)

```
<app>/
  AGENTS.md                 # from the kit repo's templates/AGENTS.project.md
  compose.yaml              # db + api + worker (+ web in prod mode)
  .env.example              # placeholders only; real .env is git-ignored
  api/                      # FastAPI (Python 3.12, uv) or Spring Boot (Java 21)
    app/ domain/ adapters/ tests/
  worker/                   # long-running jobs: AI inference, optimization, sync bridge
  web/                      # React + TypeScript + Vite
  db/migrations/            # Alembic or Flyway: schema only changes through migrations
  ops/backup.ps1 ops/restore.ps1 ops/register-tasks.ps1
  docs/adr/
```

Architecture inside `api/` and `worker/`: **ports and adapters**. `domain/` has no imports
from FastAPI, SQLAlchemy, Graph or the file system. `adapters/` implements the ports
(`RecordStore`, `FileStore`, `ModelRunner`, `Clock`). This is what makes "move to Azure
later" a config change.

## compose.yaml baseline

```yaml
services:
  db:
    image: postgres:16            # pin a digest once approved
    environment:
      POSTGRES_USER: app
      POSTGRES_DB: app
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    volumes: [dbdata:/var/lib/postgresql/data]
    ports: ["127.0.0.1:5432:5432"]   # localhost only, never 0.0.0.0
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app"]
      interval: 10s
  api:
    build: ./api
    env_file: .env
    depends_on: { db: { condition: service_healthy } }
    ports: ["127.0.0.1:8000:8000"]
  worker:
    build: ./worker
    env_file: .env
    volumes:
      - "${SYNC_ROOT}:/sync"          # the OneDrive-synced SharePoint libraries
    depends_on: { db: { condition: service_healthy } }
secrets:
  db_password: { file: ./secrets/db_password.txt }   # git-ignored
volumes: { dbdata: {} }
```

Windows notes:
- Bind-mounting a OneDrive folder into a container works, but file-change events across the WSL2 boundary are unreliable. **Poll** the folder (every 30–60 s); don't rely on inotify.
- Keep git repos outside OneDrive. Keep *data exchange* folders inside it.
- Line endings: `.gitattributes` with `* text=auto` and `*.sh text eol=lf`.

## Production-ready checklist (local edition)

- [ ] `docker compose up` from a clean clone works with only `.env` filled in
- [ ] Health endpoints (`/healthz` liveness, `/readyz` checks DB + sync folder)
- [ ] Structured JSON logs to a rotating file. No PII or secrets in logs
- [ ] Migrations run automatically at startup, or as an explicit step that is documented
- [ ] Backup scheduled (`ops/register-tasks.ps1` → Task Scheduler) and a **restore tested**
- [ ] Runs as a non-admin user; ports bound to 127.0.0.1 unless IT approved LAN exposure
- [ ] `README` has a 5-line run book: start, stop, logs, backup, restore
- [ ] Known limits written down (e.g. "laptop sleep pauses jobs")

## Serving to other devices (tablets on the floor)

Browsers only allow camera and microphone on **HTTPS** origins (or `localhost`). A laptop
serving `http://10.x.x.x` to a tablet will *not* get camera access. That needs an
IT-issued certificate and a firewall rule, which is an approval item. Until then, mobile
capture stays in Power Apps (see the Gemba design).

## Python defaults

`uv` for env/lockfile, `ruff` for lint+format, `pytest`, `pydantic` for schemas, `httpx`
for HTTP, `structlog` or stdlib `logging` with a JSON formatter. Check each against the
approved list before adding it.

## Java defaults

Spring Boot 3, Java 21, Gradle or Maven wrapper committed, Flyway, Testcontainers (needs
the Docker socket; check it works with the chosen runtime).
