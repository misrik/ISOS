#!/bin/zsh
printf '\e[8;36;200t'
printf '\e]0;zsh — lab2\a'
cd /Users/polinka/soa/lab2
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker pause prosthesis-wear-tracking-service-2'
p 'python3 scripts/lb_test.py 6 | tail -11'
p 'docker compose logs --no-log-prefix --since 40s discomfort-service | grep wear-tracking | head -4 | cut -c1-200'
p 'sleep 5'
p 'curl -s localhost:8500/v1/health/checks/wear-tracking-service | jq -r '\''.[] | [.ServiceID, .Status, .Output[0:60]] | @tsv'\'''
echo $$ > /Users/polinka/soa/_build/real2/run/t_fail/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
