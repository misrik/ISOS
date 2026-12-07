#!/bin/zsh
printf '\e[8;50;175t'
printf '\e]0;zsh — lab3\a'
cd /Users/polinka/soa/lab3
clear
printf '\e[?25l'
PS=$(zsh -i -c 'print -r -- $PROMPT' 2>/dev/null | tail -1)
p() { print -nP "$PS"; print -r -- "$1"; eval "$1"; }
p 'docker compose exec -T postgres psql -U postgres -d profile_db -c "SELECT left(id::text,8) AS id, routing_key, to_char(created_at AT TIME ZONE '\''Europe/Kyiv'\'','\''HH24:MI:SS.MS'\'') AS created, to_char(published_at AT TIME ZONE '\''Europe/Kyiv'\'','\''HH24:MI:SS.MS'\'') AS published, attempts, coalesce(last_error,'\'''\'') AS last_error FROM outbox ORDER BY created_at DESC LIMIT 8"'
p 'docker compose exec -T postgres psql -U postgres -d wear_db -c "SELECT left(s.id::text,8) AS saga, s.state, w.status AS session, coalesce(s.reason,'\'''\'') AS reason FROM sagas s JOIN wear_sessions w ON w.id=s.session_id ORDER BY s.created_at"'
p 'docker compose exec -T postgres psql -U postgres -d notification_db -c "SELECT left(message_id::text,8) AS message_id, routing_key, queue, to_char(received_at AT TIME ZONE '\''Europe/Kyiv'\'','\''HH24:MI:SS.MS'\'') AS received FROM inbox ORDER BY received_at DESC LIMIT 6"'
echo $$ > /Users/polinka/soa/_build/real2/run/t3_psql/done
export SHELL_SESSIONS_DISABLE=1
printf '\e[?25h'
exec zsh -i
