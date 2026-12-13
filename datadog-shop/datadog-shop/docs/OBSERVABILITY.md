# Configure and use the Datadog environment

## Dashboard contract

`datadog/dashboard.json` is the complete widget configuration, including queries, layout, filters, grouping and display types. Its template variables are `env=lab` and `service=*`. Timeseries and top lists use those selectors; the service map, logs, deployment events, monitor summary and Kubernetes panels have explicit scopes stated below. Set the time range to **Past 15 minutes** for exercises and **Past 1 hour** for release comparison.

Use the dashboard menu -> Import dashboard JSON, paste the entire file, save, then select `service:payment` to inspect that service's graphs. The health summary reflects imported monitors, not an independent synthetic measurement.

| Widgets | Exact query/configuration | Grouping or meaning |
|---|---|---|
| Overall health | Manage Status, `tag:app:trace-coffee`, counts and list | All imported lab monitors |
| P50/P95/P99 | `p50:trace.flask.request{$env,$service} by {service}`; replace p50 with p95/p99 | Server duration in seconds |
| Throughput | `sum:trace.flask.request.hits{$env,$service} by {service}.as_rate()` | Requests/sec per service |
| Errors | `sum:trace.flask.request.errors{$env,$service} by {service}.as_rate()` | Server errors/sec |
| Error percentage | `100 * default_zero(sum:trace.flask.request.errors{$env,$service} by {service}.as_rate()) / sum:trace.flask.request.hits{$env,$service} by {service}.as_rate()` | Missing denominator means no traffic, not 0% |
| Service dependencies | `servicemap`, service `gateway`, filters `["env:lab"]` | Upstream frontend, downstream user/order; open order to see payment |
| Slow endpoints | Top list: `p95:trace.flask.request{$env,$service} by {service,resource_name}` | P95 by normalized route |
| Failing endpoints | Top list: `sum:trace.flask.request.errors{$env,$service} by {service,resource_name}.as_count()` | Error count in selected range |
| Release comparison | `p95:trace.flask.request{$env,$service} by {service,version}` | Compare equal-load windows |
| Host CPU | `100 - avg:system.cpu.idle{$env} by {host}` | Percent busy |
| Host memory | `avg:system.mem.pct_usable{$env} by {host}` | Fraction available, 0–1 |
| Disk | `max:system.disk.in_use{$env} by {host,device}` | Used fraction, 0–1 |
| Host network | `sum:system.net.bytes_rcvd{$env} by {host}` and `sum:system.net.bytes_sent{$env} by {host}` | Bytes/sec |
| Container CPU | `100 * avg:container.cpu.usage{$env,$service} by {service,container_name} / avg:container.cpu.limit{$env,$service} by {service,container_name}` | Both operands are nanocores |
| Container memory | `100 * avg:container.memory.usage{$env,$service} by {service,container_name} / avg:container.memory.limit{$env,$service} by {service,container_name}` | Percentage of explicit byte limit |
| Restarts | `max:container.restarts{$env,$service} by {service,container_name}` | Cumulative counter; recreation may reset it |
| DB connections | `sum:postgresql.connections{$env,service:postgres} by {db}` | Baseline Postgres integration |
| DB transactions | `sum:postgresql.commits{$env,service:postgres} by {db}` | Use metric metadata to confirm displayed unit |
| K8s restarts | `max:kubernetes_state.container.restarts{kube_namespace:shop} by {pod_name,kube_container_name}` | Only populated on Kubernetes |
| K8s availability | `max:kubernetes_state.deployment.replicas_unavailable{kube_namespace:shop} by {kube_deployment}` | Unavailable desired replicas |
| K8s memory | `avg:kubernetes.memory.usage{kube_namespace:shop} by {pod_name}` | Bytes |
| K8s CPU | `avg:kubernetes.cpu.usage.total{kube_namespace:shop} by {pod_name} / 1000000000` | Nanocores converted to cores |
| DBM query time | `sum:postgresql.queries.time{$env,service:postgres} by {query_signature}` | Optional DBM product; not automatically a per-query average |
| Logs | `env:lab (service:frontend OR service:gateway OR service:user OR service:order OR service:payment)` | Descending timestamp; timestamp/service/status/message columns |
| Release events | `tags:app:trace-coffee tags:deployment` | Events emitted explicitly by the provisioning script |

The API still supports the `servicemap` widget. In the current UI you can also choose **Topology Map -> Service Map**, service `gateway`, environment `lab`, then add a second map for `order` to include its payment edge. The trace flame graph shows the full transaction, whereas a service map is an aggregate dependency view. See [Topology Map](https://docs.datadoghq.com/dashboards/widgets/topology_map/).

Latency percentiles use the distribution `trace.flask.request`. Do not apply p95 to `.duration`; that legacy metric is an aggregate duration and is unsuitable for percentiles. APM request metrics and retained searchable traces have different sampling/retention behavior. See [trace metrics](https://docs.datadoghq.com/tracing/metrics/metrics_namespace/). Metric availability and tags are documented in [Docker metrics](https://docs.datadoghq.com/containers/docker/data_collected/) and [Kubernetes metrics](https://docs.datadoghq.com/containers/kubernetes/data_collected/).

Health checks contribute to unfiltered Flask metrics. For customer experience, select `POST /checkout` in frontend Resources. The provided traffic monitors and SLO use `resource_name:post_/checkout`, the expected normalized metric tag for that resource. **Verify this value in Metrics Explorer's resource_name selector before enabling those objects**; if your SDK configuration produces a different tag, replace it in `monitors.json` and `slo.json`. Trace Explorer uses the display value: `env:lab service:frontend resource_name:"POST /checkout"`.

## Drill into an individual service

1. On the dashboard select `service:payment`. Compare P95, error rate, traffic and resource pressure at the same timestamp.
2. Open APM -> Services -> payment -> Resources -> `POST /payments`. Inspect throughput, latency distribution, errors and version.
3. Open Trace Explorer: `env:lab service:payment @duration:>1s`. Sort by duration descending. For failures use `env:lab service:payment status:error`.
4. Select a trace. Follow parent/child relationships, not just the longest inclusive duration. Upstream spans include downstream waiting, so adding all span durations double-counts nested work. Look for the critical path and high self time, long SQL spans, or a slow outbound request.
5. Select the relevant span -> Logs. If linking fails, search Logs for `env:lab service:payment` and the `dd.trace_id` string from that span. Ensure JSON parsing recognizes `dd.trace_id` and `dd.span_id` as strings. A custom pipeline may need a trace-ID remapper to the reserved `trace_id` attribute.
6. Fix the cause, replay the same workload, and compare the same percentile over equivalent windows. Check both client results and server telemetry.

## Monitors and alert policy

The exact request bodies are in `monitors.json`; `provision.py` calls `/api/v1/monitor/validate` before creating anything. They use multi-alert grouping where specified. No email/Slack/PagerDuty is embedded in source. `DD_NOTIFY` inserts a destination into actionable messages. Enable a notification integration in Datadog first, then send a test notification from the monitor UI to your lab channel.

| Monitor | Window / threshold | Group | Operational interpretation |
|---|---|---|---|
| P95 latency | 5m; warning 0.5s, critical 1s | service | Sustained customer-path delay; inspect downstream trace |
| Error ratio | Sum over 5m; warning 2%, critical 5% | service | Uses ratio of counts, not average of per-minute ratios |
| Readiness | Last 3 HTTP checks critical; no data 5m | service | Agent polls about every 15s; alert after repeated failure |
| CPU pressure | 10m; warning 70%, critical 85% of limit | service, container_name | Check CPU throttling before raising limits |
| Memory pressure | 5m; warning 70%, critical 85% of limit | service, container_name | Memory usage includes more than live application heap |
| Restart increase | Current max 5m versus prior 5m; increase >0 | service, container_name | Counter heuristic; confirm runtime events and IDs |
| High checkout traffic | Average 5m >20 RPS; warning 10 | frontend checkout | A lab capacity threshold, not learned anomaly detection |
| Missing checkout traffic | 10m count <1 | frontend checkout | Only useful while continuous load is expected |
| K8s restarts, optional | Counter change >0 | pod_name, kube_container_name | Inspect terminated reason and previous logs |
| K8s availability, optional | Max unavailable replicas over 5m >0 | kube_deployment | Can trigger during rollouts; tune duration/downtime |

The supplied error monitor is deliberately responsive for small lab traffic. Before production paging, create a volume monitor such as `sum(last_5m):sum:trace.flask.request.hits{env:lab} by {service}.as_count() > 100`, then a **composite** monitor `ERROR_MONITOR_ID && VOLUME_MONITOR_ID`, with matching service groups. Notify on the composite and keep the component monitors non-paging. This prevents one error in two requests from paging. Set recovery thresholds below alert thresholds (for example latency 0.8s, error ratio 2%, CPU/memory 75%), add a new-group delay for ephemeral containers, and apply planned maintenance downtime.

Most metric monitors use no-data notifications disabled because stopping lab traffic is normal. Readiness enables them to distinguish an absent Agent/check from an OK service. A count below one and an entirely missing metric series are different cases: the missing-traffic monitor does not guarantee a no-data outage page. For a real availability check, use the active HTTP check or an external Synthetic API test. Avoid declaring zero traffic or a blank graph healthy.

An alert message includes the service group, environment, dashboard -> APM -> trace -> logs workflow, the runbook file and recovery validation. In production publish these docs at an internal URL and replace the local file reference with a clickable runbook. Route each service to its owning team.

## Advanced capabilities and entitlements

| Capability | Lab status and additional setup | Access/product consideration |
|---|---|---|
| APM service map and release tracking | Enabled through traces and consistent env/service/version | APM access and ingestion/retention settings |
| Catalog / Internal Developer Portal | `catalog.json` contains supported v2.2 definitions; edit team and add real runbook/repo links, then `python scripts/provision.py --apply --catalog` | Catalog permissions; additional IDP capabilities depend on plan |
| Availability SLO | Verify route tag, then `python scripts/provision.py --apply --slo` | SLO permissions; no success signal when denominator is absent |
| Error Tracking | Generate payment exceptions; inspect Error Tracking issues, stack and affected version | Availability depends on Error Tracking/APM plan and configuration |
| Continuous Profiler | Set `DD_PROFILING_ENABLED=true` in `.env`; recreate payment | Profiling entitlement/support for Linux Python required |
| Database Monitoring | Set `dbm:true` in Postgres check; restart Agent; additional steps below | Separate DBM access/billing may apply |
| Browser RUM | Install browser SDK and add RUM application ID/client token | RUM access/billing; distinct from server APM |
| Session Replay | Off; optional later with privacy review | Separate configuration and applicable entitlement |
| Anomaly detection | Optional after a historical traffic baseline | Depends on monitor/product access and available history |
| Network Performance / Network Path | Not enabled by this lab | Extra Agent configuration and product access; host network graphs are not NPM |

Check your organization's enabled products and plan; do not infer entitlement from an empty panel. Supported catalog schemas and API choices are described in [the entity model](https://docs.datadoghq.com/internal_developer_portal/catalog/entity_model/).

### SLO and error budget

The supplied metric SLO counts non-server-error frontend checkouts divided by all frontend checkouts, with a **99.5% target over 7 days**. It excludes health endpoints. HTTP 4xx are treated as non-server failures; change the numerator if your business definition requires every accepted order to succeed. A 0.5% error budget allows 500 bad events per 100,000 requests. Burn rate is observed bad fraction divided by 0.005. For real paging, use Datadog's SLO burn-rate monitor with paired short/long windows rather than a single instantaneous ratio. Configure it only after generating enough traffic to validate the SLI.

### Database Monitoring

The lab already preloads `pg_stat_statements`, sets query text size and IO timing, creates the extension in `shop`, and grants `pg_monitor` to the dedicated monitoring user. Base Postgres integration metrics and traced psycopg queries work without DBM.

Change `dbm: false` to `dbm: true` in `datadog/conf.d/postgres.d/conf.yaml`, then:

```powershell
docker compose restart datadog
docker compose exec datadog agent check postgres
python scripts/fault.py slow-db
python scripts/load.py --rps 2 --seconds 180
python scripts/fault.py reset
```

Open Databases -> Postgres -> Query Metrics / Query Samples. For explain plans, complete the monitoring-role schema/function grants in the current [self-hosted Postgres DBM instructions](https://docs.datadoghq.com/database_monitoring/setup_postgres/selfhosted/); this lab does not grant arbitrary table access or install a privileged explain helper by default. Query snapshots are sampled, so not every fast query appears. APM SQL spans and DBM query metrics are separate datasets. For direct APM-to-DBM correlation, additionally enable the supported Python `DD_DBM_PROPAGATION_MODE=full` setting and verify psycopg support for your installed version; this is not needed for seeing SQL durations in traces.

### Profiler

```powershell
# After editing DD_PROFILING_ENABLED=true in .env:
docker compose up -d --force-recreate payment
python scripts/fault.py cpu
python scripts/load.py --rps 3 --seconds 180
python scripts/fault.py reset
```

In APM -> Profiles filter `service:payment env:lab`. Compare CPU and wall-time profiles. The arithmetic loop should dominate CPU during the fault. Profiling uploads and flame graphs require product access and enough collection time. See [Python profiler enablement](https://docs.datadoghq.com/profiler/enabling/python/).

### RUM (optional browser-to-backend trace)

Create a Browser RUM application in Datadog and use its generated SDK installation snippet in `services/static/index.html` before the checkout script. Use the current SDK version offered by the wizard. Configure:

```javascript
window.DD_RUM.onReady(function () {
  window.DD_RUM.init({
    applicationId: 'YOUR_RUM_APPLICATION_ID',
    clientToken: 'YOUR_PUBLIC_RUM_CLIENT_TOKEN',
    site: 'datadoghq.com', service: 'trace-coffee-browser',
    env: 'lab', version: '1.0.0',
    sessionSampleRate: 100, sessionReplaySampleRate: 0,
    traceSampleRate: 100, traceContextInjection: 'sampled',
    allowedTracingUrls: [{match: /^http:\/\/(localhost|127\.0\.0\.1):8080\//, propagatorTypes: ['datadog','tracecontext']}],
    defaultPrivacyLevel: 'mask-user-input'
  });
});
```

Use a **public RUM client token**, never an API or application key in HTML. Rebuild frontend and click through the browser, since the Python load generator does not create browser RUM sessions. Open the RUM resource event for `/checkout` and follow its backend trace. Requests are same-origin here; cross-origin deployments also need correct CORS/preflight permissions for tracing headers. See [RUM trace correlation](https://docs.datadoghq.com/tracing/other_telemetry/rum/) and [SDK upgrades](https://docs.datadoghq.com/real_user_monitoring/guide/browser-sdk-upgrade/).

### Learned traffic anomalies

After at least several daily cycles of sustained traffic, create a metric anomaly monitor for the verified checkout resource:

```text
avg(last_1h):anomalies(sum:trace.flask.request.hits{env:lab,service:frontend,resource_name:post_/checkout}.as_rate(), 'agile', 3, direction='both', alert_window='last_15m', interval=60, count_default_zero='true', seasonality='daily') >= 1
```

Set trigger window 15m, recovery window 15m, critical anomalous fraction 1. Preview against historical data and validate with the API before enabling notifications. This detects deviations from history; the base >20 RPS monitor remains the immediate lab capacity guard. Do not expect a useful seasonal baseline from a five-minute run. See [anomaly monitor configuration](https://docs.datadoghq.com/monitors/types/anomaly/).
