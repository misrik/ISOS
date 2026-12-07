#!/bin/zsh
# Reset LR4 agent test data to the seed state (Ivanenko 120/15/480, Kovalenko: no regimen, 2 discomfort entries)
cd /Users/polinka/soa/lab4
U=$(grep ^POSTGRES_USER .env | cut -d= -f2); K=93e43575-b6c7-489f-b10a-4e2c97df07c2; I=78203a99-8e37-471c-95e3-33ea17ab7b51
q(){ docker compose exec -T postgres psql -qt -U $U -d $1 -c "$2"; }
q profile_db "delete from regimens where patient_id='$K'; update regimens set max_continuous_wear_min=120, break_duration_min=15, daily_target_min=480 where patient_id='$I'"
q wear_db "delete from saga_log where saga_id in (select id from sagas where session_id in (select id from wear_sessions where status='Active')); delete from sagas where session_id in (select id from wear_sessions where status='Active'); delete from wear_sessions where status='Active'"
q discomfort_db "delete from discomfort_entries where patient_id='$K' and score not in (3,5); delete from discomfort_entries where patient_id='$I'"
q profile_db "select patient_id, max_continuous_wear_min, break_duration_min, daily_target_min from regimens"
