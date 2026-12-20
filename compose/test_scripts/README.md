# Loki validation scripts

These scripts check that Loki can **receive**, **store**, and **return** log data. They only talk to Loki's HTTP API with `curl`. They do not inspect Loki's config or containers.

Assumes Loki is already running and reachable at `http://localhost:3100`.

## What the two tools are

- **Loki** stores logs. You send logs in, then query them back with LogQL.
- **Prometheus** stores metrics (numbers over time). Loki exposes its own metrics, and Prometheus can scrape them.
- **PromQL** is the query language you type in the Prometheus UI.

## 1. Send a log and confirm it is stored

On the Mac, open Terminal:

```bash
cd compose/test_scripts
chmod +x validate-loki.sh cleanup-loki.sh
./validate-loki.sh
```

What it does:

1. `POST /loki/api/v1/push` sends one log line labeled `job="loki-validation"`.
2. Waits 2 seconds so Loki can store it.
3. `GET /loki/api/v1/query_range` asks Loki for logs with that label.
4. Prints `SUCCESS` if the same log line comes back.

If Loki is on another host or port:

```bash
LOKI_URL=http://OTHER_HOST:3100 ./validate-loki.sh
```

## 2. Clean up the test logs

```bash
./cleanup-loki.sh
```

This asks Loki to delete logs with `job="loki-validation"`. Deletion is not instant; Loki applies it in the background.

## 3. Check Loki metrics in Prometheus

Prometheus must scrape Loki. In `compose/prometheus.yaml` you need a job like:

```yaml
  - job_name: 'loki'
    static_configs:
      - targets: ['loki:3100']
```

Then restart Prometheus (`docker compose restart prometheus` from the `compose/` folder) and wait about 15–30 seconds.

Open Prometheus: [http://localhost:9090](http://localhost:9090)

Paste one query at a time into the query box and click **Execute**.

### Is Loki up?

```promql
up{job="loki"}
```

`1` means Prometheus can scrape Loki. `0` means Loki is down or unreachable from Prometheus.

### Did Loki receive any log lines?

```promql
loki_distributor_lines_received_total
```

This counter goes up when logs are pushed. Run `./validate-loki.sh`, wait for the next scrape, then run the query again. The number should increase.

### How fast are logs arriving?

```promql
rate(loki_distributor_lines_received_total[5m])
```

Average log lines per second over the last 5 minutes. After the validation script it should be greater than `0` for a short time.

### Are push or query requests failing?

```promql
sum(rate(loki_request_duration_seconds_count{status_code=~"5.."}[5m])) by (route)
```

Server errors grouped by API route. A healthy Loki should show `0` or an empty result.

### How many log streams is Loki holding in memory?

```promql
loki_ingester_memory_streams
```

Each unique set of labels is a stream. After the validation script you should see at least the `loki-validation` stream.
