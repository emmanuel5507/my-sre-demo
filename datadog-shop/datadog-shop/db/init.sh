#!/bin/sh
set -eu
APP_PASSWORD=$(cat /run/secrets/db_app_password)
MON_PASSWORD=$(cat /run/secrets/db_monitor_password)
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=app_password="$APP_PASSWORD" --set=mon_password="$MON_PASSWORD" <<'SQL'
CREATE USER shop WITH PASSWORD :'app_password';
CREATE USER datadog WITH PASSWORD :'mon_password';
GRANT pg_monitor TO datadog;
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
CREATE TABLE users (id INTEGER PRIMARY KEY, tier TEXT NOT NULL);
INSERT INTO users VALUES (1,'standard'),(2,'premium'),(3,'standard');
CREATE TABLE orders (id UUID PRIMARY KEY, user_id INTEGER REFERENCES users(id), amount_cents INTEGER NOT NULL, payment_status TEXT NOT NULL, created_at TIMESTAMPTZ DEFAULT now());
GRANT CONNECT ON DATABASE shop TO shop, datadog;
GRANT USAGE ON SCHEMA public TO shop, datadog;
GRANT SELECT ON users TO shop;
GRANT SELECT, INSERT ON orders TO shop;
SQL
