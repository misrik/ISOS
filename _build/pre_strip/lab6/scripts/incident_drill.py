#!/usr/bin/env python3
"""ЛР6: навчання з реагування на інциденти (запускати під навантаженням scripts/load.py).

  1) деградація латентності одного інстансу (chaos delay)  -> HighLatencyP99 -> n8n: тікет, AI-тріаж, авто-відкат
  2) падіння інстансу (docker pause)                         -> InstanceDown   -> n8n: тікет [critical]
  3) брокер недоступний (docker compose stop rabbitmq)       -> ReplicationLag -> n8n: тікет
Кожен крок друкується з часом, тож вивід і є хронологією інциденту.
"""
import json
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def say(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def get(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read() or b"null")


def sh(*cmd):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True).stdout


def alerts():
    return {(a["labels"]["alertname"], a["labels"].get("container", "")): a["status"]["state"]
            for a in get("http://localhost:9093/api/v2/alerts")}


def tickets():
    return get("http://localhost:8099/tickets")


def wait(pred, timeout, step=3):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = pred()
        if r:
            return r
        time.sleep(step)
    return None


# 1. latency
say("scenario 1: chaos delay 900 ms on wear-tracking-service-2")
out = sh("python3", "-I", "scripts/chaos.py", "wear-tracking-service", "2", "--delay", "900")
c2 = json.loads(out.split("-> ", 1)[1])["instance"]
st = wait(lambda: alerts().get(("HighLatencyP99", c2)) == "active", 240)
say(f"Alertmanager: HighLatencyP99 ({c2}) firing" if st else "HighLatencyP99 did not fire")
t = wait(lambda: [x for x in tickets() if "p99" in x["title"] and x["remediation"]], 240)
if t:
    say(f"n8n: ticket {t[0]['key']} created, AI triage received, auto rollback done")
    say(f"   triage: {(t[0]['triage'] or '')[:150]}")
    say(f"   action: {t[0]['remediation']}")
t = wait(lambda: [x for x in tickets() if "p99" in x["title"] and x["status"] == "Resolved"], 240)
say(f"alert resolved -> ticket {t[0]['key']} closed" if t else "latency ticket was not closed")

# 2. node down
say("scenario 2: docker pause prosthesis-wear-tracking-service-3 (node down)")
sh("docker", "pause", "prosthesis-wear-tracking-service-3")
st = wait(lambda: [k for k, v in alerts().items() if k[0] == "InstanceDown" and v == "active"], 120)
say(f"Alertmanager: InstanceDown ({st[0][1]}) firing" if st else "InstanceDown did not fire")
t = wait(lambda: [x for x in tickets() if x["title"].startswith("Instance") and x["status"] == "Open"], 180)
if t:
    say(f"n8n: ticket {t[0]['key']} [{t[0]['severity']}] created")
time.sleep(20)
sh("docker", "unpause", "prosthesis-wear-tracking-service-3")
say("docker unpause: instance is back")
t = wait(lambda: [x for x in tickets() if x["title"].startswith("Instance") and x["status"] == "Resolved"], 180)
say(f"alert resolved -> ticket {t[0]['key']} closed" if t else "InstanceDown ticket was not closed")

# 3. replication lag
say("scenario 3: docker compose stop rabbitmq (events pile up in the outbox)")
sh("docker", "compose", "stop", "rabbitmq")
st = wait(lambda: [k for k, v in alerts().items() if k[0] == "ReplicationLag" and v == "active"], 150)
say(f"Alertmanager: ReplicationLag firing on {len(st)} instance(s)" if st else "ReplicationLag did not fire")
t = wait(lambda: [x for x in tickets() if "Outbox" in x["title"]], 180)
if t:
    say(f"n8n: ticket {t[0]['key']} (ReplicationLag) created")
time.sleep(20)
sh("docker", "compose", "start", "rabbitmq")
say("docker compose start rabbitmq")
t = wait(lambda: [x for x in tickets() if "Outbox" in x["title"]] and
         all(x["status"] == "Resolved" for x in tickets() if "Outbox" in x["title"]), 240)
say("all ReplicationLag tickets closed" if t else "lag tickets are still open")

ts = tickets()
say(f"tickets: {len(ts)} in total, {sum(x['status'] == 'Resolved' for x in ts)} resolved")
