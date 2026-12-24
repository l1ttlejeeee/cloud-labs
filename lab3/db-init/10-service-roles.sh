#!/bin/sh
# Окрема роль і схема для кожного мікросервісу: auth_svc бачить лише схему auth,
# tasks_svc — лише tasks. Виконується один раз під час ініціалізації тому БД.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
     -v auth_pw="$AUTH_DB_PASSWORD" -v tasks_pw="$TASKS_DB_PASSWORD" <<'SQL'
CREATE ROLE auth_svc  LOGIN PASSWORD :'auth_pw';
CREATE ROLE tasks_svc LOGIN PASSWORD :'tasks_pw';
CREATE SCHEMA auth  AUTHORIZATION auth_svc;
CREATE SCHEMA tasks AUTHORIZATION tasks_svc;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SQL
