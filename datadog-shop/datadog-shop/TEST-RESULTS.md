# Validation results — 13 December 2026

## Passed in the authoring workspace

- Python syntax compilation of application, scripts and tests.
- Docker Compose v2 configuration validation: `docker compose -f compose.yaml config --quiet`.
- Parsing every supplied JSON and YAML file.
- Datadog API client **2.63.0** schema deserialization for dashboard, base/Kubernetes monitors and SLO payloads. This checks payload structure, not account-specific metric/query validity.
- **11 application tests**: all five liveness/readiness contracts, input validation, checkout forwarding, gateway dependency order, injected error/reset, controlled upstream timeout, no order persistence after failed payment, and parameterized user lookup. Database calls are mocked in these tests.
- **Five-service localhost HTTP integration test**: successful checkout through real Flask HTTP servers; five `flask.request` entry spans share one trace; downstream parent IDs resolve to collected spans; logs from all five services carry a matching nonzero trace ID. A test-only sink captures spans locally; SQL is mocked, and no spans are sent to Datadog.

The integration test caught and led to a fix for correlation-context field names in current ddtrace. The formatter accepts the current `dd.trace_id`/`dd.span_id` keys and older unprefixed keys.

Application packages used for local behavior tests: Python 3.12, Flask 3.1.3, Requests 2.34.2, psycopg 3.3.10, ddtrace 4.17.3. Direct application dependencies are pinned; transitive dependencies and base image digests still need a Linux build lock/record. Gunicorn 23.0.0 is configured for the Linux containers and was not executed on the Windows authoring host.

## Not verified here

- Docker image builds, container startup, Gunicorn, live PostgreSQL migrations/queries, cgroup limits and actual fault behavior in containers. Docker CLI is installed, but the Linux engine named pipe was unavailable; launching Docker Desktop did not make it available during this task.
- Kubernetes apply/rollout or Helm installation; no cluster deployment was performed.
- Agent startup/secret resolution, metrics/logs/APM intake, dashboard rendering, monitor server-side validation, notification delivery, DBM, RUM, profiling and SaaS correlation. No Datadog API/application key was supplied, and no Datadog objects were created.

These are remaining acceptance checks, not passing results. Follow [the validation checklist](docs/VALIDATION.md) after starting Docker and entering credentials locally.

## Reproduce the local tests

From the repository directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:DD_TRACE_ENABLED = 'false'
.\.venv\Scripts\python.exe -m pytest tests/test_app.py -q
Remove-Item Env:DD_TRACE_ENABLED
.\.venv\Scripts\python.exe tests/network_trace.py
.\.venv\Scripts\python.exe scripts/validate_assets.py
docker compose config --quiet
```

On Linux/macOS replace the venv interpreter path with `.venv/bin/python`; use `DD_TRACE_ENABLED=false .venv/bin/python -m pytest tests/test_app.py -q` for the unit-test command. The network test enables tracing internally and captures it locally.

