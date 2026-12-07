#!/bin/zsh
printf '\e[8;15;150t'
printf '\e]0;zsh — lab2\a'
cd /Users/polinka/soa/lab2
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose ps --format "table {{.Name}}\t{{.Status}}\t{{.Ports}}"'
echo $$ > /Users/polinka/soa/_build/real2/run/t_ps/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
