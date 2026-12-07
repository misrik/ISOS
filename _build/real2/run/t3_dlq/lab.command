#!/bin/zsh
printf '\e[8;34;205t'
printf '\e]0;zsh — lab3\a'
cd /Users/polinka/soa/lab3
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'python3 scripts/saga_demo.py dlq'
p 'docker compose logs -t --no-log-prefix --since 8s patient-profile-service wear-tracking-service discomfort-service reminder-service notification-service reporting-service | sort | cut -d" " -f2- | cut -c1-200 | grep -E "Processing failed|wear-tracking-service.dlq|SAGA|cancelled\] eventId" | grep -vE "reporting|OUTBOX: stored"'
echo $$ > /Users/polinka/soa/_build/real2/run/t3_dlq/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
