#!/bin/zsh
printf '\e[8;52;210t'
printf '\e]0;zsh — lab2\a'
cd /Users/polinka/soa/lab2
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose logs -t --no-log-prefix --since 4m patient-profile-service wear-tracking-service discomfort-service reminder-service notification-service reporting-service | sort | cut -d" " -f2- | grep -E "AMQP (publish|consume)|PUSH|EMAIL|scheduled|is due|cancelled" | cut -c1-205 | head -48'
echo $$ > /Users/polinka/soa/_build/real2/run/t_async_logs/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
