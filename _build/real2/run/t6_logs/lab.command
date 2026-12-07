#!/bin/zsh
printf '\e[8;20;205t'
printf '\e]0;zsh — lab6\a'
cd /Users/polinka/soa/lab6
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose logs --no-log-prefix --since 20s wear-tracking-service | grep trace_id | head -6'
echo $$ > /Users/polinka/soa/_build/real2/run/t6_logs/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
