"""ЛР6: значення метрик для табл. 1 – з Prometheus на момент знімків у нормальному режимі (mtime tid.txt)."""
import json
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
T = (HERE / "tid.txt").stat().st_mtime


def prom(q):
    url = "http://localhost:9090/api/v1/query?" + urllib.parse.urlencode({"query": q, "time": T})
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read())["data"]["result"]


rows = []
for q, lbl in [("0.50", "p50"), ("0.95", "p95"), ("0.99", "p99")]:
    for r in prom(f'histogram_quantile({q}, sum by (le, job) (rate(http_server_request_duration_seconds_bucket{{route!="unmatched"}}[1m])))'):
        rows.append((r["metric"]["job"], lbl, float(r["value"][1])))
thr = {r["metric"]["job"]: float(r["value"][1]) for r in prom('sum by (job) (rate(http_server_requests_total{route!="unmatched"}[1m]))')}
err = {r["metric"]["job"]: float(r["value"][1]) for r in prom(
    'sum by (job) (rate(http_server_requests_total{status=~"5.."}[1m])) / sum by (job) (rate(http_server_requests_total[1m]))')}
dist = [(r["metric"]["container"], float(r["value"][1])) for r in prom(
    'sum by (container) (rate(http_server_requests_total{job="wear-tracking-service"}[2m]))')]
lag = [(r["metric"]["job"], float(r["value"][1])) for r in prom(
    'histogram_quantile(0.95, sum by (le, job) (rate(outbox_publish_lag_seconds_bucket[2m])))')]
(HERE / "promql.json").write_text(json.dumps({"lat": rows, "thr": thr, "err": err, "dist": dist, "lag": lag}))
print(json.dumps({"thr": thr, "dist": dist}, indent=1))
