# Incident workbook

Run each experiment separately. Keep `python scripts/load.py --rps 2 --seconds 600` running unless an exercise says otherwise. Record baseline P95/error rate/RPS, trigger time, affected version, one trace ID, one log and the recovery measurement. `python scripts/fault.py reset` replaces all fault settings with `{}`. These controls are mounted files, not public HTTP endpoints.

For each incident use the same path: **dashboard -> affected service/resource -> representative trace -> span-correlated logs -> root cause -> fix -> equivalent-load verification**. The table describes expected observations, not measurements from your machine.

## 1. A slow microservice

```powershell
python scripts/fault.py slow-payment
```

Frontend, gateway, order and payment P95 should rise. User should remain near baseline. Open frontend `POST /checkout`, select a slow trace, then expand order -> payment. A `lab.delay` span in payment contributes about 1.2 seconds. The corresponding payment log contains `fault_delay delay_ms=1200`. Root cause: application waiting in payment, not CPU saturation or SQL.

```powershell
python scripts/fault.py reset
python scripts/smoke.py
```

Confirm fresh traces lose the delay span and latency recovers; a five-minute aggregate retains old slow requests until the window rolls forward. In a real case inspect payment provider timing, connection acquisition and timeouts before scaling replicas.

## 2. Increased API latency across several services

```powershell
python scripts/fault.py multi-slow
```

The dashboard shows both user and payment latency increasing. Open a frontend trace: gateway waits about 0.5s for user and later order waits about 0.9s for payment. Correlate logs in both services using the shared trace ID. Root cause: two sequential bottlenecks, adding roughly 1.4s to the critical path. Do not sum frontend + gateway + order inclusive times; those overlap. Reset faults and verify both downstream resources recover. If one service remains slow in a real incident, investigate it independently instead of declaring the entire chain fixed.

## 3. HTTP 500 errors and propagated failures

```powershell
python scripts/fault.py errors
```

Payment returns injected HTTP 500 about half the time. Upstream services deliberately translate dependency failures to HTTP 502; the original 500 remains visible in payment's span. Dashboard error rate -> payment -> `POST /payments` -> error trace -> `request_failed` log and stack identifies `RuntimeError: injected lab failure`. Upstream `upstream_failed` logs identify the dependency but are symptoms. No order row is inserted when authorization fails. Reset, verify successful checkouts, and watch error-rate monitors recover. For a real deployment, repair the failing code/configuration or roll back; blindly retrying payments can double-charge without idempotency.

## 4. Database query latency

```powershell
python scripts/fault.py slow-db
```

Dashboard frontend latency -> user -> `GET /users/<int:user_id>` -> trace: a psycopg SQL span for `SELECT pg_sleep(...)` takes about 1.5 seconds. Correlated user logs show total request time; application CPU remains modest. With DBM enabled, inspect the database's active query samples/wait analysis at the same timestamp. The expected wait is PostgreSQL's sleep timeout, not lock contention. A SELECT by indexed primary key follows it.

```powershell
docker compose exec postgres psql -U postgres -d shop -c "SELECT state, wait_event_type, wait_event, query FROM pg_stat_activity WHERE datname='shop' AND state='active';"
python scripts/fault.py reset
```

In a real incident distinguish slow query execution, connection setup/pool waiting, lock wait and network time. Check `EXPLAIN` for the specific normalized query and realistic parameters before adding indexes. The exercise injects latency; it does not demonstrate that this small table needs a new index.

## 5. CPU or memory pressure

```powershell
python scripts/fault.py cpu
python scripts/load.py --rps 5 --seconds 180
```

Dashboard container CPU % -> payment service -> slow trace shows `lab.cpu`; correlated request logs show longer elapsed time. With profiling enabled, the arithmetic loop dominates CPU. The GIL and 0.5 CPU limit produce queueing: more threads do not make CPU-bound Python faster. Reset the fault, compare profiles, then consider algorithm changes, processes or replicas in a real application.

For memory pressure:

```powershell
python scripts/fault.py memory
python scripts/load.py --rps 6 --seconds 120
python scripts/fault.py reset
```

Each active payment request temporarily allocates 64 MiB. Observe container memory and concurrent requests; exact peaks depend on thread overlap and allocator reuse. Traces show latency, but do not directly measure every allocation. Correlated completion logs bound the time window; use profiler/allocation tooling and RSS trends for root cause. This bounded exercise may approach the container limit under concurrency. Check restart state if the service vanishes. Do not raise limits as the only response to an unbounded production leak.

## 6. Container restarts and OOMKilled

A controlled process failure:

```powershell
docker compose exec payment python -c "import os; os.kill(int(open('/tmp/gunicorn.pid').read()), 9)"
docker compose ps
docker compose logs --tail=40 payment
```

The container should restart due to `unless-stopped`. During the gap, frontend errors map to the missing payment dependency. A killed process cannot finish/export its trace or flush its logs; missing telemetry is expected. Check the restart counter, runtime events and last log before failure rather than inventing a final exception.

For an OOM exercise, exhaust only the payment container's memory limit:

```powershell
docker compose exec payment python -c "import time; blocks=[]; exec('while True:\n blocks.append(bytearray(16*1024*1024))\n time.sleep(0.05)')"
$paymentId = docker compose ps -q payment
docker inspect $paymentId --format '{{.State.OOMKilled}} {{.RestartCount}} {{.State.ExitCode}}'
docker events --since 10m --until 1s --filter container=$paymentId --filter event=oom
```

The kernel may kill the allocation subprocess rather than PID 1. In that case the container might stay running and `State.OOMKilled`/restart count may not change; an OOM event is stronger evidence than assuming every exit 137 means OOM. If the application was restarted, check the preceding memory graph and its last logs. Stop the allocation command if it has not exited, reset faults, and run the smoke test. The command is for this disposable container only.

For a deterministic Kubernetes OOM reason, run a dedicated small pod in the lab namespace:

```powershell
kubectl apply -f k8s/oom-demo.yaml
kubectl get pod oom-demo -n shop -w
# After a restart, stop watching with Ctrl+C:
kubectl describe pod oom-demo -n shop
kubectl logs oom-demo -n shop --previous
kubectl delete pod oom-demo -n shop
```

Kubernetes dashboard -> affected pod -> restart/termination events identifies `OOMKilled`. This diagnostic pod has no application trace; for an application crash, inspect failed upstream traces at that timestamp. Correlate pod UID and container ID to avoid attributing a new pod's counter to an old instance.

## 7. Sudden traffic increase

```powershell
python scripts/load.py --rps 25 --seconds 360 --workers 64
```

Dashboard frontend RPS rises; if capacity is exhausted, latency/errors and CPU follow. Select a slow trace and determine whether time is in payment, SQL, or upstream waiting. Correlated logs distinguish failures from normal completed requests. Compare `scheduled`, response counts and `generator_dropped`: if the generator saturates, configured RPS is not achieved RPS. The >20 RPS monitor uses a five-minute average and may not fire if the app/generator cannot sustain that throughput.

Return to 2 RPS. If demand is real, use admission control/rate limits, scale the constrained service, and verify the DB/provider can support the extra concurrency. Traffic spikes are not automatically attacks. Do not scale every service without evidence.

## 8. Deployment performance regression

Collect a five-minute baseline at 2 RPS. Edit `.env`: set `PAYMENT_VERSION=1.1.0`. Then:

```powershell
docker compose up -d --build payment
python scripts/fault.py regression
python scripts/provision.py --apply --event 1.1.0
python scripts/load.py --rps 2 --seconds 300
```

The event records the release; version tags separate old/new payment traffic. The fault simulates a bad release by adding 700ms. Dashboard release comparison -> payment version 1.1.0 -> trace -> `lab.delay` and correlated versioned logs establishes the mechanism. Version correlation alone is not proof: compare load, resource limits and downstream dependencies too.

Rollback: reset faults, set `PAYMENT_VERSION=1.0.0` again, and recreate payment:

```powershell
python scripts/fault.py reset
docker compose up -d --build payment
python scripts/provision.py --apply --event 1.0.0
python scripts/smoke.py
```

For a real regression use a previously built immutable image digest. This lab rebuilds identical application code with different version metadata and an explicit injected delay; it does not pretend to deploy a different source revision.

## Common failures

| Symptom | Check and resolution |
|---|---|
| Docker named-pipe error | Start Docker Desktop, select Linux containers, wait for `docker info` to succeed |
| Image pull failure | Verify registry access/proxy, disk space and Docker login if your registry requires it |
| `permission denied` reading secret | Check mounted filename and readable mode for container UID; parent directory stays private on host |
| Postgres password authentication failed | Secret files must match roles created in the persisted database; rotate both sides together |
| No APM services | Agent status APM section; same Compose network; `DD_AGENT_HOST=datadog`; TCP 8126 non-local enabled; API key/site match |
| Five independent traces instead of one | Confirm `ddtrace-run` wraps Gunicorn, Requests instrumentation is active, and proxies preserve tracing headers |
| No application logs | Check `com.datadoghq.ad.logs` labels, Docker socket, logs intake status and Datadog exclusion/index rules |
| Logs visible but no trace link | Parse JSON, keep correlation IDs as strings, verify same env/service and trace retention window |
| Empty percentile chart | Correct operation is `flask.request` with schema v0; inspect metric/tag selectors; use latency distribution |
| No DB metrics | `agent check postgres`; check DB hostname, dedicated monitor password, `pg_monitor`, and Agent secret resolution |
| Empty Kubernetes/DBM panels on Compose | Expected unless those optional environments/products are configured |
| Monitor validation HTTP 403 | API/application key site or permissions mismatch; no need to paste keys into chat |
| Monitor no data after stopping load | Inspect HTTP health checks and Agent reporting; no traffic is distinct from service health |
| Agent memory limit exceeded | Inspect its restart/OOM evidence; raise its resource limit for enabled products, then remeasure |
