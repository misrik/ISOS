#!/bin/zsh
printf '\e[8;16;150t'
printf '\e]0;zsh — lab3\a'
cd /Users/polinka/soa/lab3
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'python3 scripts/saga_demo.py success'
echo $$ > /Users/polinka/soa/_build/real2/run/t3_success/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
