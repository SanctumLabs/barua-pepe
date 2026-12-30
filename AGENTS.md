# AGENTS.md

## What this is

Barua Pepe is an email gateway. A FastAPI service accepts email requests over HTTP (HTTP Basic
auth) and publishes them to RabbitMQ through Celery. A Celery worker sends each request through an
email provider: SMTP by default, with SendGrid as a fallback when SMTP explicitly rejects the
request. When `MAIL_SMTP_ENABLED=False`, SendGrid is the only provider. A Mailchimp Transactional
adapter exists but is not wired into provider selection. Redis is the Celery result backend.
Prometheus metrics are served at `/metrics`.

Domain vocabulary is in `CONTEXT.md`. An audit of the current design and its known defects is in
`docs/architecture/`. Its findings are filed as issues #858–#898.

## Layout

```
app/__init__.py          FastAPI app, startup/shutdown hooks, router wiring
app/api/                 HTTP routes (mailer: POST {BASE_URL}/sendmail; monitoring: /healthz, /metrics) and DTOs
app/application/         dispatch_email use case (port)
app/infra/               Celery dispatcher adapter, exception handlers, middleware
app/domain/entities/     EmailRequest, sender, recipient, attachment (pydantic)
app/services/mail/       provider adapters (smtp_proxy, sendgrid, mailchimp), delivery_policy (fallback rule), mailer
app/services/auth/       HTTP Basic auth dependency
app/worker/              Celery app and queue/exchange declarations (incl. dead-letter exchange)
app/tasks/               Celery tasks: mail_sending_task, mail_error_task, mail_analytics_task
app/exporter/            Celery event stream -> Prometheus exporter (started in the API process)
app/config.py            pydantic-settings Config (env vars, .env)
app/logger.py            loguru setup (files in development, JSON on stdout otherwise)
docker/                  RabbitMQ config and definitions loaded by docker-compose
tests/                   pytest suite; tests/integration needs Docker
```

## Setup

Python 3.10 (`.python-version`, `Pipfile`). Install the locked dev and default sets the same way
CI does (`pipenv requirements --dev` + `pip install --no-deps`). With uv:

```
uv venv -p 3.10 .venv && source .venv/bin/activate
uv pip install pipenv
pipenv requirements --dev > requirements.txt
uv pip install --no-deps -r requirements.txt
```

## Lint and test

```
make lint        # pylint app; must exit 0
pytest           # or: make test
```

`tests/integration/test_dlx_e2e.py` runs `docker compose up -d broker` itself. It needs a running
Docker daemon, and it stops the broker container when it finishes (`docker compose up -d broker`
again before running the app). Don't run a local Celery
worker on the app queues while it runs: the worker consumes the messages the test checks for.

## Run locally

```
docker compose up -d broker cache smtp      # RabbitMQ, Redis, MailHog (SMTP :1025, UI :8025)
docker compose exec broker rabbitmqctl add_user barua-pepe '<password>'
docker compose exec broker rabbitmqctl set_permissions -p / barua-pepe ".*" ".*" ".*"
export BROKER_HOST=localhost BROKER_USER=barua-pepe BROKER_PASSWORD='<password>' \
       RESULT_BACKEND_USERNAME= RESULT_BACKEND_PASSWORD= USERNAME='<api user>' PASSWORD='<api password>'
uvicorn app:app --port 5000
celery -A app.worker.celery_app worker -l info -Q barua-queue --concurrency=1
```

Then `POST http://localhost:5000/api/v1/baruapepe/sendmail` with Basic auth and a JSON body:
`from`, `to`, optional `cc`/`bcc`, `subject`, `message`, and optional `attachments` with
base64 `content`, `filename` and `type`. The API returns 202, and the message appears in MailHog.
This needs the redis pin from #943; with the older lock, every send returns 500.

The image builds with `docker build .`; the container runs `python asgi_server.py` and serves
`/healthz` on port 5000. With `ENV=production`, startup refuses default SMTP credentials and,
once #945 is merged, the default API `USERNAME`/`PASSWORD`.

## Conventions

- Branches: `develop` is the default and integration branch (semantic-release prereleases);
  `main` is the release branch. Work on a topic branch and open a PR into `develop`. Don't push
  to `develop` or `main` directly.
- Commits: Conventional Commits, following commitlint rules (there is no commitlint config in
  the repo). Lower-case subject, header ≤ 100 characters, body lines ≤ 100 characters, e.g.
  `fix(smtp): ...`, `build(deps): ...`. semantic-release (`.releaserc`, default
  commit-analyzer) derives versions from them.
- Style: pylint must pass. Black config is in `.toml`, but Black is not enforced in CI.

## Known gaps

Each item links the issue that tracks it.

- CI (#871): Tests runs on `workflow_run` of Lint and checks out the default branch, not the PR
  head. Lint runs on push only. The Slack and Sentry workflows wait on workflow names that don't
  exist.
- Dependencies (#873): `Pipfile.lock`'s `develop` section pins older celery, kombu and urllib3
  than `default`. Python 3.10 is past end of life.
- Queues (#866): the primary queues have a 5 s `x-message-ttl`, so a backlog over 5 s is
  dead-lettered. The error task only logs (#881).
- Enqueue (#872): the enqueue is synchronous inside an async route. A broker or Redis outage
  blocks the API and returns 500, not 503.
- No persisted message state, idempotency or status API (#875, #876). One shared Basic-auth
  credential (#888). No attachment limits (#884).
- README drift (#895): it mentions `make run-worker`, but the Makefile targets are
  `run-email-worker`, `run-error-worker` and `run-analytics-worker`.
