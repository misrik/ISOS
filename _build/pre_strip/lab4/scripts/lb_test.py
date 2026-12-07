#!/usr/bin/env python3
"""Перевірка горизонтального масштабування і балансування навантаження.

Надсилає N запитів /api/chain через gateway і рахує, які інстанси обробили
кожен «хоп» ланцюжка (gateway -> discomfort -> wear-tracking -> patient-profile).
"""
import collections
import json
import sys
import urllib.request

GW = "http://localhost:8080"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 12

with urllib.request.urlopen(GW + "/registry") as r:
    registry = json.load(r)
print("Реєстр Consul (healthy-інстанси):")
for name, inst in registry.items():
    print(f"  {name:<24} {len(inst)}: " + ", ".join(i["id"].rsplit("-", 1)[1] + "@" + i["address"] for i in inst))

counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
print(f"\n{N} запитів GET /api/chain:")
for i in range(1, N + 1):
    with urllib.request.urlopen(f"{GW}/api/chain?msg=req{i}") as r:
        body = json.load(r)
    path = []
    for hop in body["hops"]:
        counts[hop["service"]][hop["instance"]] += 1
        path.append(f"{hop['service'].split('-')[0]}[{hop['instance'][:4]}]")
    print(f"  #{i:<2} " + " -> ".join(path))

print("\nРозподіл запитів по інстансах:")
for service, c in counts.items():
    print(f"  {service:<24} " + "  ".join(f"{inst}: {n}" for inst, n in sorted(c.items())))
