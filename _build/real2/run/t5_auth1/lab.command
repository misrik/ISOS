#!/bin/zsh
printf '\e[8;40;200t'
printf '\e]0;zsh — lab5\a'
cd /Users/polinka/soa/lab5
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
source /Users/polinka/soa/_build/real5/tokens.env
p 'python3 scripts/auth_demo.py $CLINICIAN_TOKEN $PATIENT_TOKEN $SID $CSRF 1-4'
echo $$ > /Users/polinka/soa/_build/real2/run/t5_auth1/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
