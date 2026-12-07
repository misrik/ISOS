#!/bin/zsh
printf '\e[8;37;175t'
printf '\e]0;zsh — lab6\a'
cd /Users/polinka/soa/lab6
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'python3 scripts/incident_drill.py'
echo $$ > /Users/polinka/soa/_build/real2/run/t6_timeline/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
