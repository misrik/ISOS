"""ЛР6: повний прогін – навантаження, Terminal-знімки, навчання з інцидентів, браузерні знімки."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "real2"))
from realshot import shot  # noqa

HERE = Path(__file__).parent
SP = HERE.parent
LAB = "/Users/polinka/soa/lab6"
OUT = HERE / "png"
PY = str(SP / "venv/bin/python")


def S(name, cmds, cols, rows, pre=None):
    shot(name, cmds, LAB, cols, rows, out_dir=OUT, title="zsh — lab6", pre=pre, timeout=2400)


def browser(mode, wait=True):
    p = subprocess.Popen([PY, str(HERE / "shooter6.py"), mode], cwd=SP)
    return p.wait() if wait else p


# тестовий власник n8n (значення з .env стенда)
env = dict(l.split("=", 1) for l in Path(LAB, ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
try:
    urllib.request.urlopen(urllib.request.Request(
        "http://localhost:5678/rest/owner/setup", method="POST", headers={"content-type": "application/json"},
        data=json.dumps({"email": env["N8N_OWNER_EMAIL"], "firstName": "Lab", "lastName": "Six",
                         "password": env["N8N_OWNER_PASSWORD"]}).encode()), timeout=20)
except Exception as e:
    print("n8n owner:", e)

load = subprocess.Popen(["python3", "-I", "scripts/load.py", "--seconds", "3000", "--rps", "10"], cwd=LAB,
                        stdout=open(HERE / "load.txt", "w"), stderr=subprocess.STDOUT)
time.sleep(90)
browser("ok")
TID = (HERE / "tid.txt").read_text().strip()

S("t6_metrics", ['curl -s localhost:8080/metrics | grep -E "^(http_server_request_duration_seconds_(bucket|count|sum)).*method=\\"GET\\",route=\\"/api/\\{path:path\\}\\",status=\\"200\\""',
                 'curl -s localhost:8080/metrics | grep -E "^(http_server_requests_total|http_client_request_duration_seconds_count)" | grep -v unmatched | head -14'],
  190, 36)
S("t6_logs", ["docker compose logs --no-log-prefix --since 20s wear-tracking-service | grep trace_id | head -6"], 205, 20)
S("t6_loki", ["echo $TID",
              'curl -sG localhost:3100/loki/api/v1/query_range --data-urlencode "query={compose_service=~\\".+\\"} |= \\"$TID\\"" '
              '--data-urlencode limit=40 --data-urlencode "start=$(( ($(date +%s) - 600) * 1000000000 ))" '
              '| jq -r ".data.result[].values[] | .[1]" | sort | cut -c1-200'],
  205, 34, pre=[f"export TID={TID}"])

inc = browser("incidents", wait=False)
S("t6_timeline", ["python3 scripts/incident_drill.py"], 175, 37)
inc.wait(timeout=3600)
browser("final")
load.terminate()
print("DONE")
