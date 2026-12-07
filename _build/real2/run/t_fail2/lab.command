#!/bin/zsh
printf '\e[8;40;150t'
printf '\e]0;zsh — lab2\a'
cd /Users/polinka/soa/lab2
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'python3 scripts/lb_test.py 6 | tail -13'
p 'docker unpause prosthesis-wear-tracking-service-2'
p 'sleep 10'
p 'python3 scripts/lb_test.py 6 | tail -13'
echo $$ > /Users/polinka/soa/_build/real2/run/t_fail2/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
