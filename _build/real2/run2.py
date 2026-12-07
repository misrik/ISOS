"""ЛР2: справжні скріншоти вікон Terminal для звіту."""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from realshot import HERE, shot  # noqa

LAB = "/Users/polinka/soa/lab2"
SP = HERE.parent   # /Users/polinka/soa/_build
T = "zsh — lab2"
S = ["gateway", "patient-profile-service", "wear-tracking-service", "discomfort-service", "reminder-service",
     "notification-service", "reporting-service"]

shot("t_deploy", ["./deploy.sh 2>&1 | grep -vE \"^(#|Step|Sending| --->|Successfully|Removing| Image)\" | tail -60"],
     LAB, 150, 62, title=T)
shot("t_ps", ['docker compose ps --format "table {{.Name}}\\t{{.Status}}\\t{{.Ports}}"'], LAB, 150, 15, title=T)
shot("t_startup", ["docker compose logs --no-log-prefix " + " ".join(S) + " | grep -E \"Consul:|RabbitMQ:\" | sort"],
     LAB, 200, 26, title=T)
shot("t_chain", ["python3 scripts/demo.py --part 1"], LAB, 190, 14, title=T)
shot("t_profile", ["python3 scripts/demo.py --part 2", "python3 scripts/demo.py --part 3"], LAB, 150, 56, title=T)
shot("t_discomfort", ["python3 scripts/demo.py --part 4"], LAB, 150, 32, title=T)
shot("t_reminder", ["python3 scripts/demo.py --part 5", "python3 scripts/demo.py --part 6"], LAB, 170, 42, title=T)
shot("t_report", ["python3 scripts/demo.py --part 7"], LAB, 150, 52, title=T)
shot("t_sync_logs", ["docker compose logs -t --no-log-prefix --since 4m discomfort-service wear-tracking-service "
                     "| sort | grep \"HTTP GET\" | cut -d\" \" -f2- | cut -c1-200"], LAB, 205, 16, title=T)
shot("t_async_logs", ["docker compose logs -t --no-log-prefix --since 4m " + " ".join(S[1:]) +
                      " | sort | cut -d\" \" -f2- | grep -E \"AMQP (publish|consume)|PUSH|EMAIL|scheduled|is due|cancelled\" "
                      "| cut -c1-205 | head -48"], LAB, 210, 52, title=T)
shot("t_scale", ["docker compose up -d --wait --no-recreate --scale wear-tracking-service=3 "
                 "--scale patient-profile-service=2 --scale discomfort-service=2 --scale reminder-service=2 2>&1 "
                 "| grep -E \"Started|Healthy\" | grep -E \"\\-[23] \"",
                 'docker compose ps --format "table {{.Name}}\\t{{.Status}}"'], LAB, 130, 44, title=T)
time.sleep(5)
shot("t_lb", ["python3 scripts/lb_test.py 12"], LAB, 150, 34, title=T)
shot("t_async", ["python3 scripts/async_scale_test.py 6"], LAB, 120, 15, title=T)

# браузерні скріншоти Consul і RabbitMQ (з фоновим трафіком для графіків RabbitMQ)
traffic = subprocess.Popen(["/bin/zsh", "-c", "for i in 1 2 3 4 5 6 7 8; do python3 -I scripts/async_scale_test.py 4 "
                            ">/dev/null 2>&1; done"], cwd=LAB)
subprocess.run([str(SP / "venv/bin/python"), str(SP / "shots.py"), str(HERE / "png"), "consul"], cwd=SP)
subprocess.run([str(SP / "venv/bin/python"), str(SP / "shots.py"), str(HERE / "png"), "rabbit"], cwd=SP)
traffic.wait()

shot("t_fail", ["docker pause prosthesis-wear-tracking-service-2",
                "python3 scripts/lb_test.py 6 | tail -11",
                "docker compose logs --no-log-prefix --since 40s discomfort-service | grep wear-tracking | head -4 "
                "| cut -c1-200",
                "sleep 5",
                "curl -s localhost:8500/v1/health/checks/wear-tracking-service | jq -r '.[] | [.ServiceID, .Status, "
                ".Output[0:60]] | @tsv'"], LAB, 200, 36, title=T)
subprocess.run([str(SP / "venv/bin/python"), str(SP / "shots.py"), str(HERE / "png"), "critical"], cwd=SP)
shot("t_fail2", ["python3 scripts/lb_test.py 6 | tail -13",
                 "docker unpause prosthesis-wear-tracking-service-2",
                 "sleep 10",
                 "python3 scripts/lb_test.py 6 | tail -13"], LAB, 150, 40, title=T)
shot("t_reliability", ["python3 scripts/reliability_test.py"], LAB, 200, 30, title=T)
print("DONE")
