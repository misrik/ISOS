#!/usr/bin/env python3
"""Генерує дашборд Grafana «Prosthesis – SOA observability» (ЛР6)."""
import json
from pathlib import Path

P = {"type": "prometheus", "uid": "prom"}
L = {"type": "loki", "uid": "loki"}
panels, y = [], 0


def row(title):
    global y
    panels.append({"type": "row", "title": title, "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "collapsed": False,
                   "id": len(panels) + 1, "panels": []})
    y += 1


def panel(kind, title, targets, x, w, h=8, unit=None, ds=P, **extra):
    p = {"id": len(panels) + 1, "type": kind, "title": title, "datasource": ds,
         "gridPos": {"x": x, "y": y, "w": w, "h": h},
         "targets": [{"refId": chr(65 + i), "datasource": ds, "expr": e, "legendFormat": lf}
                     for i, (e, lf) in enumerate(targets)],
         "fieldConfig": {"defaults": {}, "overrides": []}, "options": {}}
    if unit:
        p["fieldConfig"]["defaults"]["unit"] = unit
    if kind == "timeseries":
        p["fieldConfig"]["defaults"]["custom"] = {"lineWidth": 2, "fillOpacity": 8, "showPoints": "never"}
        p["options"] = {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}
    p.update(extra)
    panels.append(p)


SVC = 'job!~"prometheus|rabbitmq"'
row("Cluster health")
panel("stat", "Healthy instances", [(f"count(up{{{SVC}}} == 1)", "")], 0, 4, 5,
      options={"colorMode": "background", "graphMode": "none"},
      fieldConfig={"defaults": {"thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]}}, "overrides": []})
panel("stat", "Down instances", [(f"count(up{{{SVC}}} == 0) or vector(0)", "")], 4, 4, 5,
      options={"colorMode": "background", "graphMode": "none"},
      fieldConfig={"defaults": {"thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None},
                                                                              {"color": "red", "value": 1}]}}, "overrides": []})
panel("stat", "Firing alerts", [('count(ALERTS{alertstate="firing"}) or vector(0)', "")], 8, 4, 5,
      options={"colorMode": "background", "graphMode": "none"},
      fieldConfig={"defaults": {"thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None},
                                                                              {"color": "orange", "value": 1}]}}, "overrides": []})
panel("state-timeline", "Instance up (coordinator + shards)", [(f"up{{{SVC}}}", "{{job}} {{container}}")], 12, 12, 5,
      fieldConfig={"defaults": {"mappings": [{"type": "value", "options": {"0": {"text": "DOWN", "color": "red"},
                                                                         "1": {"text": "UP", "color": "green"}}}]},
                   "overrides": []}, options={"showValue": "never", "legend": {"showLegend": False}})
y += 5

row("Latency (p50 / p95 / p99) and throughput")
lat = 'sum by (le) (rate(http_server_request_duration_seconds_bucket{job="edge-gateway",route!="unmatched"}[1m]))'
panel("timeseries", "Coordinator (edge-gateway) latency", [
    (f"histogram_quantile(0.50, {lat})", "p50"), (f"histogram_quantile(0.95, {lat})", "p95"),
    (f"histogram_quantile(0.99, {lat})", "p99")], 0, 8, unit="s")
panel("timeseries", "Shards p99 latency by service", [
    ('histogram_quantile(0.99, sum by (le, job) (rate(http_server_request_duration_seconds_bucket'
     '{job!="edge-gateway",route!="unmatched"}[1m])))', "{{job}}")], 8, 8, unit="s")
panel("timeseries", "Throughput (req/s)", [
    ('sum by (job) (rate(http_server_requests_total{route!="unmatched"}[1m]))', "{{job}}")], 16, 8, unit="reqps")
y += 8
panel("timeseries", "Error rate (5xx)", [
    ('sum by (job) (rate(http_server_requests_total{status=~"5.."}[1m])) / '
     'sum by (job) (rate(http_server_requests_total[1m]))', "{{job}}")], 0, 8, unit="percentunit")
panel("timeseries", "p99 by instance (wear-tracking shards)", [
    ('histogram_quantile(0.99, sum by (le, container) (rate(http_server_request_duration_seconds_bucket'
     '{job="wear-tracking-service",route!="unmatched"}[1m])))', "{{container}}")], 8, 8, unit="s")
panel("piechart", "Shard distribution (requests by instance)", [
    ('sum by (job, container) (increase(http_server_requests_total{job=~"wear-tracking-service|patient-profile-service"}[5m]))',
     "{{job}} {{container}}")], 16, 8, options={"legend": {"displayMode": "table", "placement": "right",
                                                          "values": ["value"]}, "pieType": "donut",
                                               "reduceOptions": {"calcs": ["lastNotNull"]}})
y += 8

row("Replication lag (outbox -> broker -> consumers)")
panel("timeseries", "Outbox: oldest pending event (s)", [
    ("max by (job) (outbox_oldest_pending_seconds)", "{{job}}")], 0, 8, unit="s")
panel("timeseries", "Outbox publish lag p95", [
    ("histogram_quantile(0.95, sum by (le, job) (rate(outbox_publish_lag_seconds_bucket[1m])))", "{{job}}")],
      8, 8, unit="s")
panel("timeseries", "RabbitMQ: messages ready by queue", [
    ("sum by (queue) (rabbitmq_detailed_queue_messages_ready)", "{{queue}}")], 16, 8)
y += 8

row("Business metrics and logs")
panel("timeseries", "Domain events / min", [
    ("sum by (event) (rate(business_events_total[1m])) * 60", "{{event}}"),
    ('sum by (result) (rate(events_consumed_total[1m])) * 60', "consumed: {{result}}")], 0, 10, unit="short")
panel("logs", "Errors & warnings (Loki)", [], 10, 14, ds=L,
      options={"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending"})
panels[-1]["targets"] = [{"refId": "A", "datasource": L,
                          "expr": '{compose_service=~".+"} | json | level=~"ERROR|WARNING"'}]
y += 8

dash = {"uid": "prosthesis-soa", "title": "Prosthesis – SOA observability", "tags": ["lab6", "soa"],
        "timezone": "browser", "schemaVersion": 39, "version": 1, "refresh": "5s",
        "time": {"from": "now-15m", "to": "now"}, "panels": panels}
Path(__file__).parent.joinpath("dashboards").mkdir(exist_ok=True)
Path(__file__).parent.joinpath("dashboards", "prosthesis.json").write_text(json.dumps(dash, ensure_ascii=False, indent=1))
print("ok", len(panels))
