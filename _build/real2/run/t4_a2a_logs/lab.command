#!/bin/zsh
printf '\e[8;30;205t'
printf '\e]0;zsh — lab4\a'
cd /Users/polinka/soa/lab4
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose logs --no-log-prefix --since 6m producer-agent care-agent wear-tracking-service | grep -E "A2A|LLM decision|AMQP consume <- \[|wear.session.ended\] eventId" | sort | cut -c1-200'
echo $$ > /Users/polinka/soa/_build/real2/run/t4_a2a_logs/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
