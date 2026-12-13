# End-to-end acceptance checklist

Use this as evidence collection for your own run. A green unit test does not prove successful SaaS ingestion. Preserve timestamps and trace IDs without sharing secrets.

## Local application and deployment

- [ ] `docker info` succeeds and Linux containers are selected.
- [ ] `docker compose config --quiet` succeeds.
- [ ] All five app containers and Postgres are healthy; Agent is running when observability profile is enabled.
- [ ] `python scripts/smoke.py` passes, and PostgreSQL contains the resulting order rows.
- [ ] Bad user input returns 400; a failed payment does not create a successful order row.
- [ ] Only `127.0.0.1:8080` is published; no host binding for PostgreSQL or Agent intake.
- [ ] Resource limits, non-root app UID, read-only root, secret mounts and probes match configuration.
- [ ] `.secrets/`, `.env`, state, caches and credentials are excluded from repository sharing and image context.
- [ ] Record exact image digests and application dependency versions after building.

## Agent and telemetry

- [ ] `agent version` is >=7.75 and `agent status` reports valid API key/site without intake errors.
- [ ] APM receiver reports traces; all five services appear in `env:lab`.
- [ ] Docker/container CPU and memory graphs populate with env/service tags.
- [ ] Host graphs are understood as Docker Desktop Linux VM metrics.
- [ ] `agent check postgres` succeeds with the monitoring user; base DB connections/commits appear.
- [ ] `agent check http_check` reports all five readiness checks.
- [ ] JSON application logs appear with `service`, `env`, `version` and correlation IDs.
- [ ] A checkout spans frontend -> gateway -> user, order -> payment, and SQL.
- [ ] Child spans share a trace ID and have correct parents across HTTP boundaries.
- [ ] Span-to-log navigation opens a corresponding request/payment log; no secrets or sensitive bodies appear.
- [ ] SQL spans use parameterized queries; neither DB passwords nor card data are present.
- [ ] A service map shows real observed dependencies after traffic, not only registered services.

## Dashboard and monitor validation

- [ ] Import dashboard JSON successfully and inspect every panel for query errors.
- [ ] Service/env selectors filter applicable APM and container charts.
- [ ] P50/P95/P99 use `trace.flask.request`; units are seconds.
- [ ] Compare frontend checkout throughput with load-generator response count; health traffic explains unfiltered differences.
- [ ] Verify the `resource_name` metric tag for `POST /checkout`; adjust SLO/traffic queries if necessary.
- [ ] Empty K8s/DBM panels are labeled optional, not interpreted as healthy systems.
- [ ] `python scripts/provision.py` passes server-side monitor validation.
- [ ] Error and latency monitors trigger under a sustained fault and recover after reset/window expiry.
- [ ] Stop a dependency briefly and confirm readiness/availability detection.
- [ ] Send a monitor test notification to the intended lab destination and verify receipt.
- [ ] Production paging uses volume gates, ownership, recovery thresholds and maintenance suppression.
- [ ] Reapply with saved `.state` and confirm object updates rather than duplicates.

## Incident evidence

- [ ] Slow payment: delay span + matching warning log + recovered latency.
- [ ] Multiple slow dependencies: correct sequential critical path, no double-counting.
- [ ] 500: original payment error identified separately from upstream 502 symptoms.
- [ ] Slow SQL: psycopg span and PostgreSQL activity identify the wait.
- [ ] CPU/memory: resource pressure correlated with service, time and workload.
- [ ] Restart/OOM: container/pod runtime evidence; missing final logs recognized.
- [ ] Spike: achieved throughput and generator drops measured; bottleneck located.
- [ ] Release: env/service/version aligned across spans, logs and containers; rollback verified.

## Optional product checks

- [ ] Catalog definitions have the correct owner, actual repo and published runbook URLs.
- [ ] SLO has a nonzero denominator and a verified definition of good events.
- [ ] Error Tracking groups an injected exception with its affected version/stack.
- [ ] Profiler shows payment CPU samples during the CPU exercise.
- [ ] DBM query metrics/samples appear after enabling DBM; explain-plan setup separately completed if needed.
- [ ] RUM browser resource links to the backend trace with only a public client token in HTML.
- [ ] Anomaly monitor has sufficient historical baseline and a reviewed preview.
- [ ] Kubernetes probes, restarts, pod/node tags and Agent secret resolution work on the selected cluster.

## Exit criteria

Reset faults, rerun smoke and baseline load, confirm monitors recover, then stop the workload/Agent if the lab is not in use. Store a short incident report: impact, timeline, evidence, root cause, resolution and prevention. Do not claim end-to-end observability complete until the Agent, SaaS ingestion, trace propagation and log navigation checks have all passed in your account.
