#!/bin/zsh
printf '\e[8;40;190t'
printf '\e]0;zsh — lab4\a'
cd /Users/polinka/soa/lab4
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose run --rm agent-cli python -m agents.fc_client "Find patient Kovalenko Mariia. If she has no wear regimen yet, prescribe 120 min of continuous wear, a 15 min break and a daily target of 480 min. Then start a wear session for her and report discomfort 6: pressure, distal." 2>/dev/null'
echo $$ > /Users/polinka/soa/_build/real2/run/t4_fc2/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
