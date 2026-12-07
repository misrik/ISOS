"""ЛР5: справжні скріншоти вікон Terminal для звіту (токени з входу в браузері – у змінних середовища)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "real2"))
from realshot import shot  # noqa

HERE = Path(__file__).parent
LAB = "/Users/polinka/soa/lab5"
OUT = HERE / "png"
PRE = [f"source {HERE / 'tokens.env'}"]


def S(name, cmds, cols, rows):
    shot(name, cmds, LAB, cols, rows, out_dir=OUT, title="zsh — lab5", pre=PRE)


PF = '"Access-Control-Request-Method: PUT" -H "Access-Control-Request-Headers: authorization,content-type"'
S("t5_cors", [f'curl -si -X OPTIONS localhost:8080/api/patients -H "Origin: https://cad.kpi.ua" -H {PF} | grep -iE "^HTTP|^access-control"',
              f'curl -si -X OPTIONS localhost:8080/api/patients -H "Origin: https://evil.example" -H {PF} | grep -iE "^HTTP|^access-control|^content-length"',
              'curl -si "localhost:8080/api/patients?name=Ivan" -H "Origin: https://cad.kpi.ua" -H "Authorization: Bearer $CLINICIAN_TOKEN" | grep -iE "^HTTP|^access-control|^x-served-by"'],
  170, 27)
S("t5_jwt", ["echo $CLINICIAN_TOKEN | cut -c1-120",
             'echo $CLINICIAN_TOKEN | jq -R \'split(".") | .[0:2] | map(gsub("-";"+") | gsub("_";"/") | @base64d | fromjson) '
             '| .[1] |= {iss, aud, sub, azp, exp, iat, scope, preferred_username, name, realm_access}\''],
  150, 46)
S("t5_auth", ["python3 scripts/auth_demo.py $CLINICIAN_TOKEN $PATIENT_TOKEN $SID $CSRF"], 200, 63)
S("t5_gw", ['docker compose logs --no-log-prefix --since 10m gateway | grep -E "AUTH|AUTHZ|CSRF" | head -30 | cut -c1-200'],
  205, 26)
print("DONE")
