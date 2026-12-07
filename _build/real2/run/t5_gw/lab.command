#!/bin/zsh
printf '\e[8;26;205t'
printf '\e]0;zsh — lab5\a'
cd /Users/polinka/soa/lab5
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
source /Users/polinka/soa/_build/real5/tokens.env
p 'docker compose logs --no-log-prefix --since 10m gateway | grep -E "AUTH|AUTHZ|CSRF" | head -30 | cut -c1-200'
echo $$ > /Users/polinka/soa/_build/real2/run/t5_gw/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
