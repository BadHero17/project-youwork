#!/bin/sh
set -e

mkdir -p "$PGDATA"
chown -R postgres:postgres "$PGDATA"
chmod 700 "$PGDATA"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
    echo "Waiting for postgres-primary at ${PRIMARY_HOST}:${PRIMARY_PORT}..."
    until pg_isready -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -U "$REPLICATOR_USER"; do
        sleep 2
    done

    echo "Running pg_basebackup from ${PRIMARY_HOST}..."
    PGPASSWORD="$REPLICATOR_PASSWORD" su-exec postgres pg_basebackup \
        -h "$PRIMARY_HOST" \
        -p "$PRIMARY_PORT" \
        -U "$REPLICATOR_USER" \
        -D "$PGDATA" \
        -Fp -Xs -P -R
fi

exec su-exec postgres postgres -c hot_standby=on