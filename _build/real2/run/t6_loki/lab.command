#!/bin/zsh
printf '\e[8;34;205t'
printf '\e]0;zsh — lab6\a'
cd /Users/polinka/soa/lab6
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
export TID=0a9969130e6978db33233d805f87bba1
p 'echo $TID'
p 'curl -sG localhost:3100/loki/api/v1/query_range --data-urlencode "query={compose_service=~\".+\"} |= \"$TID\"" --data-urlencode limit=40 --data-urlencode "start=$(( ($(date +%s) - 600) * 1000000000 ))" | jq -r ".data.result[].values[] | .[1]" | sort | cut -c1-200'
echo $$ > /Users/polinka/soa/_build/real2/run/t6_loki/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
