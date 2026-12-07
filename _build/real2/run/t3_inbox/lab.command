#!/bin/zsh
printf '\e[8;30;205t'
printf '\e]0;zsh — lab3\a'
cd /Users/polinka/soa/lab3
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'python3 scripts/saga_demo.py inbox'
p 'docker compose logs -t --no-log-prefix --since 15s patient-profile-service wear-tracking-service discomfort-service reminder-service notification-service reporting-service | sort | cut -d" " -f2- | cut -c1-200 | grep 11111111'
echo $$ > /Users/polinka/soa/_build/real2/run/t3_inbox/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
