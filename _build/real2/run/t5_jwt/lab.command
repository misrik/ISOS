#!/bin/zsh
printf '\e[8;46;150t'
printf '\e]0;zsh — lab5\a'
cd /Users/polinka/soa/lab5
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
source /Users/polinka/soa/_build/real5/tokens.env
p 'echo $CLINICIAN_TOKEN | cut -c1-120'
p 'echo $CLINICIAN_TOKEN | jq -R '\''split(".") | .[0:2] | map(gsub("-";"+") | gsub("_";"/") | @base64d | fromjson) | .[1] |= {iss, aud, sub, azp, exp, iat, scope, preferred_username, name, realm_access}'\'''
echo $$ > /Users/polinka/soa/_build/real2/run/t5_jwt/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
