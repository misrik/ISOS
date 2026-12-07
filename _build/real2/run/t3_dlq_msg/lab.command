#!/bin/zsh
printf '\e[8;50;150t'
printf '\e]0;zsh — lab3\a'
cd /Users/polinka/soa/lab3
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'curl -s -u guest:guest localhost:15672/api/queues/%2F/prosthesis.dead-letter/get -H "content-type: application/json" -d '\''{"count":1,"ackmode":"ack_requeue_true","encoding":"auto"}'\'' | jq '\''.[0] | {routing_key, exchange, x_death: .properties.headers["x-death"], payload: (.payload | fromjson | {eventId, type, source, data})}'\'''
echo $$ > /Users/polinka/soa/_build/real2/run/t3_dlq_msg/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
