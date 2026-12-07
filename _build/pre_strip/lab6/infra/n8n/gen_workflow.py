#!/usr/bin/env python3
"""Генерує n8n workflow «Incident response» (ЛР6) – імпортується при старті контейнера n8n.

Alertmanager --webhook--> n8n:
  Normalize alerts -> IF firing
     ├─ так: AI triage (LLM в Ollama) -> Create ticket -> IF Slack -> Notify Slack
     │                                               └-> IF HighLatencyP99 -> Auto-rollback (chaos reset) -> Update ticket
     └─ ні (resolved): Close ticket
"""
import json
from pathlib import Path

NORMALIZE = r"""const body = $input.first().json.body || {};
return (body.alerts || []).map(a => ({ json: {
  fingerprint: a.fingerprint,
  status: a.status,
  alertname: a.labels.alertname,
  severity: a.labels.severity || 'warning',
  service: a.labels.job || a.labels.queue || '',
  container: a.labels.container || '',
  instance: a.labels.instance || '',
  title: (a.annotations && a.annotations.summary) || a.labels.alertname,
  description: (a.annotations && a.annotations.description) || '',
  startsAt: a.startsAt,
}}));"""

TRIAGE_BODY = ("={{ JSON.stringify({ model: 'qwen2.5-3b-t4', stream: false, "
               "options: { temperature: 0, num_predict: 120 }, messages: [ "
               "{ role: 'system', content: 'You are an SRE assistant for a microservice system. Answer in English, "
               "in 2 short sentences: the likely cause and the first diagnostic step.' }, "
               "{ role: 'user', content: 'Alert ' + $json.alertname + ' (' + $json.severity + '): ' + $json.title + "
               "'. ' + $json.description + ' Service: ' + $json.service + ', container: ' + $json.container } ] }) }}")

N = "$('Normalize alerts').item.json"
TICKET_BODY = ("={{ JSON.stringify({ fingerprint: " + N + ".fingerprint, status: 'firing', title: " + N + ".title, "
               "severity: " + N + ".severity, service: " + N + ".service, container: " + N + ".container, "
               "description: " + N + ".description, startsAt: " + N + ".startsAt, triage: ($json.message && $json.message.content) || 'AI triage unavailable (the LLM did not reply)' }) }}")
UPDATE_BODY = ("={{ JSON.stringify({ fingerprint: " + N + ".fingerprint, status: 'firing', title: " + N + ".title, "
               "startsAt: " + N + ".startsAt, remediation: 'Auto rollback: degradation disabled on instance ' + " + N + ".container + "
               "' (delay_ms=' + $json.delay_ms + ')' }) }}")
CLOSE_BODY = ("={{ JSON.stringify({ fingerprint: $json.fingerprint, status: 'resolved', title: $json.title, "
              "severity: $json.severity, startsAt: $json.startsAt }) }}")
SLACK_BODY = ("={{ JSON.stringify({ text: ':rotating_light: ' + $json.key + ' [' + $json.severity + '] ' + "
              "$json.title + ' – ' + ($json.triage || '') }) }}")


def http(id_, name, pos, url, body, headers=None, timeout=120000):
    p = {"method": "POST", "url": url, "sendBody": True, "specifyBody": "json", "jsonBody": body,
         "options": {"timeout": timeout}}
    if headers:
        p["sendHeaders"] = True
        p["headerParameters"] = {"parameters": [{"name": k, "value": v} for k, v in headers.items()]}
    node = {"id": id_, "name": name, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2,
            "position": pos, "parameters": p}
    if name.startswith(("AI triage", "Notify Slack")):
        node["onError"] = "continueRegularOutput"     # збій LLM/Slack не блокує створення тікета
    return node


def iff(id_, name, pos, left, op, right=None):
    cond = {"id": id_ + "-c", "leftValue": left, "operator": op}
    if right is not None:
        cond["rightValue"] = right
    return {"id": id_, "name": name, "type": "n8n-nodes-base.if", "typeVersion": 2, "position": pos,
            "parameters": {"conditions": {"options": {"caseSensitive": True, "leftValue": "",
                                                      "typeValidation": "loose"},
                                          "conditions": [cond], "combinator": "and"}, "options": {}}}


STR_EQ = {"type": "string", "operation": "equals"}
nodes = [
    {"id": "n1", "name": "Alertmanager webhook", "type": "n8n-nodes-base.webhook", "typeVersion": 2,
     "position": [0, 300], "webhookId": "7f1d2c40-5a6b-4c3d-9e8f-alertmanager1",
     "parameters": {"httpMethod": "POST", "path": "alertmanager", "responseMode": "onReceived", "options": {}}},
    {"id": "n2", "name": "Normalize alerts", "type": "n8n-nodes-base.code", "typeVersion": 2,
     "position": [220, 300], "parameters": {"jsCode": NORMALIZE}},
    iff("n3", "Firing?", [440, 300], "={{ $json.status }}", STR_EQ, "firing"),
    http("n4", "AI triage (Ollama LLM)", [680, 180], "http://ollama:11434/api/chat", TRIAGE_BODY, timeout=180000),
    http("n5", "Create ticket", [920, 180], "http://incident-tracker:8000/tickets", TICKET_BODY, timeout=10000),
    iff("n6", "HighLatencyP99?", [1160, 100], "={{ $('Normalize alerts').item.json.alertname }}", STR_EQ,
        "HighLatencyP99"),
    http("n7", "Auto-rollback (chaos reset)", [1400, 40],
         "=http://{{ $('Normalize alerts').item.json.instance }}/chaos",
         "={{ JSON.stringify({ delay_ms: 0, error_rate: 0 }) }}", {"X-Chaos-Token": "={{ $env.CHAOS_TOKEN }}"},
         timeout=10000),
    http("n8", "Update ticket (remediation)", [1640, 40], "http://incident-tracker:8000/tickets", UPDATE_BODY,
         timeout=10000),
    iff("n9", "Slack configured?", [1160, 300], "={{ $env.SLACK_WEBHOOK_URL || '' }}",
        {"type": "string", "operation": "notEmpty", "singleValue": True}),
    http("n10", "Notify Slack", [1400, 300], "={{ $env.SLACK_WEBHOOK_URL }}", SLACK_BODY, timeout=10000),
    http("n11", "Close ticket", [680, 440], "http://incident-tracker:8000/tickets", CLOSE_BODY, timeout=10000),
]
connections = {
    "Alertmanager webhook": {"main": [[{"node": "Normalize alerts", "type": "main", "index": 0}]]},
    "Normalize alerts": {"main": [[{"node": "Firing?", "type": "main", "index": 0}]]},
    "Firing?": {"main": [[{"node": "AI triage (Ollama LLM)", "type": "main", "index": 0}],
                         [{"node": "Close ticket", "type": "main", "index": 0}]]},
    "AI triage (Ollama LLM)": {"main": [[{"node": "Create ticket", "type": "main", "index": 0}]]},
    "Create ticket": {"main": [[{"node": "HighLatencyP99?", "type": "main", "index": 0},
                                {"node": "Slack configured?", "type": "main", "index": 0}]]},
    "HighLatencyP99?": {"main": [[{"node": "Auto-rollback (chaos reset)", "type": "main", "index": 0}], []]},
    "Auto-rollback (chaos reset)": {"main": [[{"node": "Update ticket (remediation)", "type": "main", "index": 0}]]},
    "Slack configured?": {"main": [[{"node": "Notify Slack", "type": "main", "index": 0}], []]},
}
wf = {"id": "incidentResponse01", "name": "AIOps: incident response", "active": True, "nodes": nodes,
      "connections": connections, "settings": {"executionOrder": "v1", "saveManualExecutions": True},
      "pinData": {}, "tags": []}
Path(__file__).with_name("incident-response.json").write_text(json.dumps([wf], ensure_ascii=False, indent=2))
print("ok")
