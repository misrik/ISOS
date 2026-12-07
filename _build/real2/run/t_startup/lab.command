#!/bin/zsh
printf '\e[8;26;200t'
printf '\e]0;zsh — lab2\a'
cd /Users/polinka/soa/lab2
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose logs --no-log-prefix gateway patient-profile-service wear-tracking-service discomfort-service reminder-service notification-service reporting-service | grep -E "Consul:|RabbitMQ:" | sort'
echo $$ > /Users/polinka/soa/_build/real2/run/t_startup/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
