#!/bin/zsh
printf '\e[8;16;205t'
printf '\e]0;zsh — lab2\a'
cd /Users/polinka/soa/lab2
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose logs -t --no-log-prefix --since 4m discomfort-service wear-tracking-service | sort | grep "HTTP GET" | cut -d" " -f2- | cut -c1-200'
echo $$ > /Users/polinka/soa/_build/real2/run/t_sync_logs/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
