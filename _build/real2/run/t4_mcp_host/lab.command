#!/bin/zsh
printf '\e[8;26;190t'
printf '\e]0;zsh — lab4\a'
cd /Users/polinka/soa/lab4
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose run --rm agent-cli python -m agents.mcp_host "What is the daily wear target of patient Ivanenko Oleh and how many discomfort entries does he have?" 2>/dev/null'
echo $$ > /Users/polinka/soa/_build/real2/run/t4_mcp_host/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
