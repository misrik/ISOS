#!/usr/bin/env python3
import json
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = dict(l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))


def say(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def get(url, headers=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=20) as r:
        return json.loads(r.read() or b"null")


def sh(*cmd):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True).stdout


def alerts():
    return {(a["labels"]["alertname"], a["labels"].get("container", "")): a["status"]["state"]
            for a in get("http://localhost:9093/api/v2/alerts")}


def tickets():
    return get("http://localhost:8099/tickets", {"Authorization": f"Bearer {ENV['INCIDENT_API_TOKEN']}"})


def wait(pred, timeout, step=3):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = pred()
        if r:
            return r
        time.sleep(step)
    return None


START = max([x["id"] for x in tickets()] or [0])
STARTED = datetime.now(timezone.utc)


def fresh(x):
    # a ticket of this drill: created now, or reopened - the tracker keeps one ticket per alert fingerprint,
    # so an alert that already fired earlier on this stand reopens its old ticket with a new starts_at
    starts = x.get("starts_at")
    return x["id"] > START or bool(starts and datetime.fromisoformat(starts.replace("Z", "+00:00")) >= STARTED)


def new_tickets(pred=lambda x: True):
    return [x for x in tickets() if fresh(x) and pred(x)]


# 0. the LLM runs on CPU: load the model before the drill, otherwise the first triage also waits for the model load
t0 = time.time()
subprocess.run(["docker", "compose", "exec", "-T", "ollama", "ollama", "run", "qwen2.5-3b-t2", "Reply OK"],
               cwd=ROOT, capture_output=True, stdin=subprocess.DEVNULL, timeout=600)   # no stdin: ollama would read it
say(f"LLM warm-up: model qwen2.5-3b-t2 (2 CPU) loaded in {time.time() - t0:.0f} s")

# 1. latency
say("scenario 1: chaos delay 900 ms on wear-tracking-service-2")
out = sh("python3", "-I", "scripts/chaos.py", "wear-tracking-service", "2", "--delay", "900")
c2 = json.loads(out.split("-> ", 1)[1])["instance"]
st = wait(lambda: alerts().get(("HighLatencyP99", c2)) == "active", 240)
say(f"Alertmanager: HighLatencyP99 ({c2}) firing" if st else "HighLatencyP99 did not fire")
mine = lambda x: "p99" in x["title"] and c2 in x["title"]
t = wait(lambda: new_tickets(lambda x: mine(x) and x["remediation"]), 300)
if t:
    say(f"n8n: ticket {t[0]['key']} created, auto rollback done")
    say(f"   action: {t[0]['remediation']}")
p99 = lambda x: "p99" in x["title"]
root = wait(lambda: new_tickets(lambda x: p99(x) and not x["correlated_with"] and x["triage"]), 600)
if root:
    say(f"   AI triage in {root[0]['key']} (first ticket of the burst): {root[0]['triage'][:110]}")
t = wait(lambda: new_tickets(lambda x: mine(x) and x["status"] == "Resolved"), 600)
say(f"alert resolved -> ticket {t[0]['key']} closed" if t else "latency ticket was not closed")
other = new_tickets(lambda x: p99(x) and not mine(x))
if other:
    linked = sum(bool(x["correlated_with"]) for x in other + new_tickets(mine))
    say(f"the delay also raised p99 of {len(other)} upstream service(s): " + ", ".join(x["key"] for x in other))
    n = len(other) + 1
    say(f"   {linked} of {n} p99 tickets correlated with the first one -> {n - linked} LLM call(s) instead of {n}")

# 2. node down
say("scenario 2: docker pause prosthesis-wear-tracking-service-3 (node down)")
sh("docker", "pause", "prosthesis-wear-tracking-service-3")
st = wait(lambda: [k for k, v in alerts().items() if k[0] == "InstanceDown" and v == "active"], 120)
say(f"Alertmanager: InstanceDown ({st[0][1]}) firing" if st else "InstanceDown did not fire")
down = lambda x: x["title"].startswith("Instance")
t = wait(lambda: new_tickets(lambda x: down(x) and x["status"] == "Open"), 600)
if t:
    say(f"n8n: ticket {t[0]['key']} [{t[0]['severity']}] created")
    t = wait(lambda: new_tickets(lambda x: down(x) and x["triage"]), 300)
    if t:
        say(f"   triage: {t[0]['triage'][:150]}")
time.sleep(20)
sh("docker", "unpause", "prosthesis-wear-tracking-service-3")
say("docker unpause: instance is back")
t = wait(lambda: new_tickets(lambda x: down(x) and x["status"] == "Resolved"), 180)
say(f"alert resolved -> ticket {t[0]['key']} closed" if t else "InstanceDown ticket was not closed")

# 2b. node down: the instance is stopped and leaves the registry -> InstanceDown cannot see it
say("scenario 2b: docker stop prosthesis-wear-tracking-service-3 (instance leaves Consul)")
sh("docker", "stop", "prosthesis-wear-tracking-service-3")
st = wait(lambda: [k for k, v in alerts().items() if k[0] == "InstanceMissing" and v == "active"], 180)
say("Alertmanager: InstanceMissing (wear-tracking-service) firing" if st else "InstanceMissing did not fire")
miss = lambda x: "missing" in x["title"]
t = wait(lambda: new_tickets(lambda x: miss(x) and x["status"] == "Open"), 600)
if t:
    say(f"n8n: ticket {t[0]['key']} [{t[0]['severity']}] {t[0]['title']}")
time.sleep(20)
sh("docker", "start", "prosthesis-wear-tracking-service-3")
say("docker start: instance registered again")
t = wait(lambda: new_tickets(lambda x: miss(x) and x["status"] == "Resolved"), 240)
say(f"alert resolved -> ticket {t[0]['key']} closed" if t else "InstanceMissing ticket was not closed")

# 3. replication lag
say("scenario 3: docker compose stop rabbitmq (events pile up in the outbox)")
sh("docker", "compose", "stop", "rabbitmq")
st = wait(lambda: [k for k, v in alerts().items() if k[0] == "ReplicationLag" and v == "active"], 150)
say(f"Alertmanager: ReplicationLag firing on {len(st)} instance(s)" if st else "ReplicationLag did not fire")
lag = lambda x: "Outbox" in x["title"]
t = wait(lambda: new_tickets(lag), 600)
if t:
    say(f"n8n: ticket {t[-1]['key']} (ReplicationLag) created")
time.sleep(20)
sh("docker", "compose", "start", "rabbitmq")
say("docker compose start rabbitmq")
t = wait(lambda: new_tickets(lag) and all(x["status"] == "Resolved" for x in new_tickets(lag)), 600)
say(f"all {len(new_tickets(lag))} ReplicationLag tickets closed" if t else "lag tickets are still open")
n = len(new_tickets(lag))
say(f"   {sum(bool(x['correlated_with']) for x in new_tickets(lag))} of {n} lag tickets correlated with the first one")

ts = new_tickets()
say(f"tickets created in this drill: {len(ts)}, resolved: {sum(x['status'] == 'Resolved' for x in ts)}")
