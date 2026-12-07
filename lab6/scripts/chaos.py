#!/usr/bin/env python3
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("service")
ap.add_argument("index", type=int)
ap.add_argument("--delay", type=int, default=0)
ap.add_argument("--errors", type=float, default=0.0)
a = ap.parse_args()

env = dict(l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
container = f"prosthesis-{a.service}-{a.index}"
ip = subprocess.run(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", container],
                    capture_output=True, text=True, check=True).stdout.strip()
code = (
    "import urllib.request,json,sys;"
    f"r=urllib.request.Request('http://{ip}:8000/chaos',method='POST',"
    f"data=json.dumps({{'delay_ms':{a.delay},'error_rate':{a.errors}}}).encode(),"
    f"headers={{'content-type':'application/json','x-chaos-token':'{env['CHAOS_TOKEN']}'}});"
    "print(urllib.request.urlopen(r).read().decode())")
out = subprocess.run(["docker", "compose", "exec", "-T", "gateway", "python", "-c", code],
                     cwd=ROOT, capture_output=True, text=True)
print(f"{container} ({ip}:8000) -> {out.stdout.strip() or out.stderr.strip()[-200:]}")
