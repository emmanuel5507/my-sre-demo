# Trace Coffee: deploy, observe, break, repair

A practical Datadog lab with five independently deployed Python services, PostgreSQL, a browser UI, traffic generation, fault injection, dashboards, monitors, and Kubernetes manifests. Docker Compose and Datadog US1 (`datadoghq.com`) are the defaults.

Start here, then follow [observability](docs/OBSERVABILITY.md), [incidents](docs/INCIDENTS.md), [Kubernetes](docs/KUBERNETES.md), and [validation](docs/VALIDATION.md). See [test results](TEST-RESULTS.md) for what was actually verified in the authoring environment.

## Architecture

```mermaid
flowchart LR
  Browser[Browser / optional RUM] -->|HTTP localhost:8080| Frontend[frontend :8000]
  Load[Python load generator] -->|POST /checkout| Frontend
  Frontend -->|POST /api/checkout| Gateway[gateway :8000]
  Gateway -->|GET /users/1| User[user :8000]
  Gateway -->|POST /orders| Order[order :8000]
  Order -->|POST /payments| Payment[payment :8000]
  User -->|SELECT| DB[(PostgreSQL 16)]
  Order -->|INSERT| DB
  Services[All five services] -.->|traces TCP 8126 / runtime metrics UDP 8125| Agent[Datadog Agent]
  Docker[Docker API / proc / cgroups] -.->|stdout logs and infrastructure| Agent
  DB -.->|Postgres integration| Agent
  Agent -->|HTTPS outbound| Datadog[Datadog US1]
  Browser -.->|optional RUM HTTPS| Datadog
```

The gateway looks up a synthetic user, then asks the order service to place an order. The order service calls a **mock** payment provider and persists the result. A successful response is HTTP 201 with a UUID order ID, `amount_cents:1299`, and `status:authorized`. There are no card details or real charges. Each service has a distinct image, process, service name, resource limit, and trace entry span. They share a short runtime to keep the lab readable; `SERVICE_ROLE` selects the routes at startup.

Flask handles HTTP, Gunicorn runs one worker with four threads, Requests makes instrumented HTTP calls, and psycopg makes parameterized SQL queries. Docker DNS resolves `gateway`, `user`, `order`, `payment`, and `postgres` on the private `shop` network. Only the frontend is published, bound to `127.0.0.1`. Agent intake and Postgres are not published to the host.

This models production operations, but is not a production commerce system: there is no authentication, payment ledger, cross-service transaction recovery, retry/idempotency protocol, HA database, or backup system. One click creates a new order. Downstream calls have timeouts and are not retried automatically. A real payment integration needs durable idempotency and reconciliation before retrying charges.

## Repository

```text
compose.yaml                    five apps, Postgres, optional Agent
.env.example                    non-secret environment and release settings
services/Dockerfile              builds one image per service via build argument
services/app.py                  role-specific routes and instrumentation examples
services/static/index.html       checkout page
services/requirements.txt        application dependencies
db/init.sh                      separate app and monitoring database roles
config/faults.json               local-only fault settings
datadog/agent.yaml               native secret backend, APM and logs
datadog/conf.d/                  PostgreSQL and HTTP readiness checks
datadog/dashboard.json           importable dashboard
datadog/monitors*.json            Compose and Kubernetes monitor payloads
datadog/slo.json                 checkout availability objective
datadog/catalog.json             service ownership metadata
k8s/app.yaml                    Namespace, Deployments, Services, PVC, ConfigMaps
k8s/datadog-values.yaml          Agent Helm values
scripts/setup.py                 generate passwords and securely prompt for API key
scripts/load.py                  bounded workload generator
scripts/fault.py                 reproducible incident controls
scripts/smoke.py                 live checkout validation
scripts/provision.py             Datadog validation, import, updates and release events
tests/test_app.py                service behavior tests with mocked dependencies
docs/                           operating instructions and incident exercises
```

JSON-formatted `.yaml` files are intentional: JSON is valid YAML. Both Docker Compose and Kubernetes accept them.

## 1. Prerequisites

Use Python 3.12+, Docker Desktop in **Linux containers** mode with Compose v2, and a Datadog organization with access to Infrastructure, APM and Logs. Allocate approximately 4 CPUs and 6 GB RAM to Docker Desktop. The services have limits of 0.5 CPU/384 MiB each; PostgreSQL has 1 CPU/512 MiB; Agent has 1 CPU/768 MiB. Normal usage is lower than the sum of the limits.

Open a terminal in this repository directory. Commands below work in PowerShell; `python` may be `python3` on Linux/macOS. Start Docker Desktop and wait until this succeeds:

```powershell
docker info
docker compose version
python --version
```

## 2. Run the application first

```powershell
python scripts/setup.py
docker compose config --quiet
docker compose up -d --build
docker compose ps
python scripts/smoke.py
```

Open <http://localhost:8080>. Click **Place sample order**. Expect HTTP 201. The smoke command checks all three user checkout paths and rejects an invalid user. Inspect stored orders:

```powershell
docker compose exec postgres psql -U postgres -d shop -c "SELECT id, amount_cents, payment_status FROM orders ORDER BY created_at DESC LIMIT 5;"
docker compose logs --tail=30 frontend gateway user order payment
```

Initial image pulls/builds may take several minutes. App services can report transient dependency failures while their peers start. Compose waits for PostgreSQL health before starting user/order. `/healthz` checks the process; `/readyz` additionally checks SQL connectivity for user/order. Readiness does not recursively call all downstream services, preventing a single failure from removing the whole dependency tree.

Before the Agent starts, trace export warnings are expected; the application still works.

## 3. Enable Datadog

In Datadog Organization Settings -> API Keys, create a lab API key. Enter it only into the local hidden prompt:

```powershell
python scripts/setup.py --datadog
docker compose --profile observability up -d
docker compose exec datadog agent version
docker compose exec datadog agent status
docker compose exec datadog agent check postgres
docker compose exec datadog agent check http_check
```

The Agent image must be **7.75 or newer** for the configured native Docker secret backend. The `:7` image follows the current Agent major. After a successful run, record and pin its digest in `DD_AGENT_IMAGE` in `.env`. The Agent reads `ENC[dd_api_key]` from a mounted secret file. The Postgres check resolves a separate read-only monitoring password. This uses Datadog's supported [native secret backend](https://docs.datadoghq.com/agent/configuration/secrets-management/).

`.secrets/` and `.env` are excluded from Git and the build context. Compose secrets are local files, not an encrypted secret store: keep the directory private, restrict Windows ACLs to your account, and never attach it to tickets. On POSIX the setup script protects the directory while allowing mounted secret files to be read by the intended container UID. Do not regenerate database passwords after the persistent database is initialized: initialization scripts only run for an empty data directory. Rotate passwords in Postgres and in the mounted files together.

The Agent uses the Docker API for container inventory and opted-in stdout logs; `/proc` and cgroups provide Linux VM infrastructure signals. Docker socket access is privileged even with a read-only bind. On Docker Desktop, host graphs describe the Linux VM, not the Windows host. APM uses container-network TCP 8126; Python runtime metrics use UDP 8125; outbound HTTPS carries telemetry to US1. See [Docker APM](https://docs.datadoghq.com/containers/docker/apm/) and [Compose Agent configuration](https://docs.datadoghq.com/containers/guide/compose-and-the-datadog-agent/).

## 4. Produce traffic and inspect a trace

```powershell
python scripts/load.py --rps 2 --seconds 300
```

Expect mostly 201 responses. This targets 600 checkouts; startup failures and machine capacity can affect the result. Output includes achieved response counts, client latency and `generator_dropped` when the load generator cannot keep up. Client percentiles include network and queueing time; APM measures server spans, so the numbers are not identical.

In Datadog APM -> Services, choose `env:lab`. Allow several minutes for intake. Open **frontend**, select `POST /checkout`, then open a trace. The flame graph should include frontend -> gateway -> user -> PostgreSQL, followed by gateway -> order -> payment and the orders INSERT. Click the payment span and its Logs tab; the `payment_authorized` log should carry the same trace ID.

`ddtrace-run` starts before application imports, automatically instrumenting Flask, Requests, and psycopg. Requests injects context; Flask extracts it. `DD_TRACE_PROPAGATION_STYLE=datadog,tracecontext` supports Datadog and W3C propagation. Each process uses `DD_SERVICE`, `DD_ENV`, and `DD_VERSION`; Docker labels match them. `DD_TRACE_SPAN_ATTRIBUTE_SCHEMA=v0` keeps `flask.request` operation names stable for this lab's queries. JSON logs use the tracer's correlation context, preserving trace IDs as strings. See [Python SDK settings](https://docs.datadoghq.com/tracing/trace_collection/library_config/python/).

The `payment.authorize` custom span isolates mock-provider work. Fault spans such as `lab.delay` expose intentional waiting. SQL spans show query duration and normalized statements. SQL values, passwords, full request bodies and user emails are not deliberately logged. Keep metric tag cardinality bounded: service, env, version and route are suitable; order IDs and trace IDs belong in traces/logs, not metric tags.

## 5. Import dashboards and monitors

Review `datadog/dashboard.json` and `datadog/monitors.json`. Either create a dashboard in Datadog and use **Import dashboard JSON**, or use the API script. An application key is required for API provisioning, in addition to the Agent API key. Give it only the permissions needed to read/write dashboards and monitors; optional SLO and catalog imports need their corresponding permissions.

```powershell
python scripts/provision.py
python scripts/provision.py --apply
```

The first command validates monitor payloads against your account without creating objects. The second validates again, then creates/updates the dashboard and monitors. The hidden application-key prompt does not persist the key. `.state/datadoghq.com.json` stores object IDs, allowing later updates. Preserve that file; losing it and reapplying creates duplicates. API operations are sequential, not transactional. On partial failure, fix the reported error and rerun with the same state. If you deleted an object in Datadog, remove its stale ID from state before reapplying. Use separate state directories for separate organizations on the same site.

No notification destination is configured by default. After connecting Slack/PagerDuty in your organization and confirming the correct destination, set `DD_NOTIFY` before provisioning. For example, in PowerShell:

```powershell
$env:DD_NOTIFY = '@slack-your-workspace-your-lab-channel'
python scripts/provision.py --apply
Remove-Item Env:DD_NOTIFY
```

Use a lab channel for exercises. Real paging should include request-volume gating, recovery thresholds, ownership and calibrated baselines; [the monitoring guide](docs/OBSERVABILITY.md) explains these.

## 6. Your first incident

In one terminal:

```powershell
python scripts/load.py --rps 2 --seconds 600
```

In another:

```powershell
python scripts/fault.py slow-payment
```

Find the frontend latency increase, follow the trace into payment, and locate `lab.delay` and its warning log. Then restore normal behavior:

```powershell
python scripts/fault.py reset
python scripts/smoke.py
```

Follow all eight exercises in [INCIDENTS.md](docs/INCIDENTS.md). Keep traffic running long enough to fill a monitor's evaluation window.

## 7. Stop and retain your data

```powershell
docker compose --profile observability down
```

This stops telemetry and retains the Postgres volume. `docker compose down -v` also deletes lab orders and database users; use it only when intentionally resetting the lab. Retained Datadog data remains subject to your account's retention settings. Delete lab monitors/dashboard/SLOs in Datadog when finished, using the IDs in `.state`.

## Production progression

Lock transitive Python dependencies and pin container digests after Linux validation; scan the images; move secrets into a managed store; use TLS, authentication, network policy and ingress; deploy replicated stateless services; add connection pooling, bounded retries for safe operations, idempotency, durable payment state and DB backups; test restore and rollback. Review ingestion sampling and log retention before increasing traffic. This lab sets a 100% trace sampling request for diagnosis, but Agent/backend limits and retention still govern which traces are searchable.
