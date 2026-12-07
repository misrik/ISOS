#!/bin/zsh
printf '\e[8;27;170t'
printf '\e]0;zsh — lab5\a'
cd /Users/polinka/soa/lab5
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
source /Users/polinka/soa/_build/real5/tokens.env
p 'curl -si -X OPTIONS localhost:8080/api/patients -H "Origin: https://cad.kpi.ua" -H "Access-Control-Request-Method: PUT" -H "Access-Control-Request-Headers: authorization,content-type" | grep -iE "^HTTP|^access-control"'
p 'curl -si -X OPTIONS localhost:8080/api/patients -H "Origin: https://evil.example" -H "Access-Control-Request-Method: PUT" -H "Access-Control-Request-Headers: authorization,content-type" | grep -iE "^HTTP|^access-control|^content-length"'
p 'curl -si "localhost:8080/api/patients?name=Ivan" -H "Origin: https://cad.kpi.ua" -H "Authorization: Bearer $CLINICIAN_TOKEN" | grep -iE "^HTTP|^access-control|^x-served-by"'
echo $$ > /Users/polinka/soa/_build/real2/run/t5_cors/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
