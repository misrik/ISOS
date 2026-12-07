#!/bin/zsh
printf '\e[8;36;190t'
printf '\e]0;zsh — lab6\a'
cd /Users/polinka/soa/lab6
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'curl -s localhost:8080/metrics | grep -E "^(http_server_request_duration_seconds_(bucket|count|sum)).*method=\"GET\",route=\"/api/\{path:path\}\",status=\"200\""'
p 'curl -s localhost:8080/metrics | grep -E "^(http_server_requests_total|http_client_request_duration_seconds_count)" | grep -v unmatched | head -14'
echo $$ > /Users/polinka/soa/_build/real2/run/t6_metrics/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
