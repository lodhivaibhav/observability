# Lab: Backend Log-to-Trace Correlation with Grafana

### 🎯 Lab Goal

Configure bidirectional correlation between logs (Loki) and traces (Tempo) in Grafana, so you can jump from a FastAPI backend log to its trace, and from a trace to its logs.

### 📝 What You'll Learn

The OTel Collector forwards logs to Loki over OTLP, and Loki stores `trace_id` and `span_id` as structured metadata. Grafana can use `trace_id` and fixed datasource UIDs to link Loki and Tempo in both directions.

This is the backend version of the frontend correlation lab. The configuration is entirely in Grafana, so the Python code stays the same.

Complete [lab-logs-auto.md](lab-logs-auto.md) first, so backend logs already carry `trace_id`.

```
Loki log  ──(derivedFields: Trace ID link)──►  Tempo trace
Tempo trace  ──(tracesToLogsV2: Logs button)──►  Loki logs
```

### 📁 Files involved in this lab

| File | Role in this lab | Do you edit it? |
|---|---|---|
| `compose/grafana-datasources.yaml` | Add datasource UIDs and the links between Loki and Tempo. | Yes |
| `compose/compose.observability.yaml` | Mounts the datasource config and the Grafana volume. | No |
| `compose/compose.dev.yaml` | Runs the stack. | No |
| `app-versions/backend/src/instrumentation.py` | Already exports logs with `trace_id`. | No |
| `app-versions/backend/src/routes.py` | Already writes the logs and spans used for testing. | No |

### 📋 Tasks

**1. Stop the stack and wipe the Grafana volume**

Removing the Grafana volume makes Grafana load the updated provisioning config from scratch. This also deletes any dashboards or settings you saved in the Grafana UI.

```bash
cd compose/
docker compose -f compose.dev.yaml down
docker volume rm compose_grafana-data
```

**2. Add UIDs to all datasources**

Open `compose/grafana-datasources.yaml`. Datasources need stable UIDs to reference each other. Add a `uid` to each one:

```yaml
datasources:
  - name: Prometheus
    uid: prometheus
    # ...

  - name: Loki
    uid: loki
    # ...

  - name: Tempo
    uid: tempo
    # ...
```

**3. Configure trace-to-log correlation in Tempo**

Replace the existing `tracesToLogsV2` block in the Tempo datasource, and point the other datasource references at the new UIDs:

```yaml
- name: Tempo
  uid: tempo
  type: tempo
  access: proxy
  url: http://tempo:3200
  editable: false
  jsonData:
    tracesToLogsV2:
      datasourceUid: loki
      filterByTraceID: true
      filterBySpanID: false
      tags:
        - key: service.name
          value: service_name
    tracesToMetrics:
      datasourceUid: prometheus
    serviceMap:
      datasourceUid: prometheus
```

**What each part does**

- `datasourceUid: loki` — the Loki datasource to query.
- `filterByTraceID: true` — filters the Loki query by the trace's `trace_id`.
- `filterBySpanID: false` — shows logs for the whole trace instead of only one span.
- `tags` — maps the span attribute `service.name` to the Loki label `service_name`, so the query is scoped to `loving-translation-backend`.

**4. Configure log-to-trace correlation in Loki**

Add `derivedFields` to the Loki datasource. This creates a clickable **Trace ID** link on each log that has a `trace_id`:

```yaml
- name: Loki
  uid: loki
  type: loki
  access: proxy
  url: http://loki:3100
  editable: false
  jsonData:
    maxLines: 1000
    derivedFields:
      - name: Trace ID
        matcherType: label
        matcherRegex: 'trace_id'
        datasourceUid: tempo
        url: '$${__value.raw}'
        urlDisplayLabel: 'Trace ID'
```

**What each part does**

- `matcherType: label` and `matcherRegex: 'trace_id'` — read the `trace_id` metadata field.
- `datasourceUid: tempo` — open the link in Tempo.
- `url: '$${__value.raw}'` — `$$` is the provisioning escape for a literal `$`. Grafana replaces it with the log's `trace_id` value.

**5. Deploy**

From the `compose/` folder:

```bash
docker compose -f compose.dev.yaml up -d
```

**6. Generate Traffic**

```bash
curl -X POST http://localhost:8000/api/items \
  -H "Content-Type: application/json" \
  -d '{"name": "notebook", "description": "course notes"}'
```

Wait about 10–15 seconds for the logs and trace to arrive.

**7. Verify log-to-trace correlation**

Open Grafana (http://localhost:3000) → Explore → Loki

```logql
{service_name="loving-translation-backend"}
```

Expand an `Item created` log. Click the **Trace ID** link to open the matching trace in Tempo.

The `Backend started` log has no link, because it is written outside a trace.

**8. Verify trace-to-log correlation**

Open Grafana → Explore → Tempo

Search for recent traces from `loving-translation-backend`. Open a `POST /api/items` trace and click the **Logs** button in the trace view. Grafana queries Loki and shows the logs for that trace, such as `Item saved`, `Downstream call completed`, and `Item created`.

### 🤖 AI Checkpoint

**Prompt:** "Why does Grafana's Loki derived field use `matcherType: label` instead of a regex when logs are ingested via the OTel Collector's OTLP protocol?"

**Evaluate the response:** Should explain that with OTLP ingestion, Loki stores `trace_id` and `span_id` as structured metadata instead of putting them in the log body. A label matcher reads that field directly, while a regex on the log body would not find it.

### 📚 Resources

- [Grafana Loki derived fields](https://grafana.com/docs/grafana/latest/datasources/loki/configure-loki-data-source/#derived-fields)
- [Grafana Tempo trace to logs](https://grafana.com/docs/grafana/latest/datasources/tempo/configure-tempo-data-source/#trace-to-logs)
- [Grafana provisioning — use of the special character $](https://grafana.com/docs/grafana/latest/administration/provisioning/#use-of-the-special-character-)
