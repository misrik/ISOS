#!/usr/bin/env python3
import collections
import json
import sys
import urllib.request

from gw_auth import auth_header

GW = "http://localhost:8080"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 12

with urllib.request.urlopen(urllib.request.Request(GW + "/registry", headers=auth_header())) as r:
    registry = json.load(r)
print("Consul registry (healthy instances):")
for name, inst in registry.items():
    print(f"  {name:<24} {len(inst)}: " + ", ".join(i["id"].rsplit("-", 1)[1] + "@" + i["address"] for i in inst))

counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
print(f"\n{N} requests GET /api/chain:")
for i in range(1, N + 1):
    with urllib.request.urlopen(urllib.request.Request(f"{GW}/api/chain?msg=req{i}", headers=auth_header())) as r:
        body = json.load(r)
    path = []
    for hop in body["hops"]:
        counts[hop["service"]][hop["instance"]] += 1
        path.append(f"{hop['service'].split('-')[0]}[{hop['instance'][:4]}]")
    print(f"  #{i:<2} " + " -> ".join(path))

print("\nRequests per instance:")
for service, c in counts.items():
    print(f"  {service:<24} " + "  ".join(f"{inst}: {n}" for inst, n in sorted(c.items())))
