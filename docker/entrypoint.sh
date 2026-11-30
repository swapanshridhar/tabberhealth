#!/bin/bash
# Start TabberHealth: fix ownership, start the embedded Postgres (unless an
# external one is configured), migrate, then run the worker and the web app.
set -eu

DATA="${TABBERHEALTH_DATA_DIR:-/data}"
BACKUPS="${TABBERHEALTH_BACKUP_DIR:-/backups}"

if [ "$(id -u)" = "0" ]; then
  PUID="${PUID:-1000}"
  PGID="${PGID:-1000}"
  [ "$(id -g tabberhealth)" = "$PGID" ] || groupmod -o -g "$PGID" tabberhealth
  [ "$(id -u tabberhealth)" = "$PUID" ] || usermod -o -u "$PUID" tabberhealth
  mkdir -p "$DATA" "$BACKUPS"
  # Anywhere in them, not just the top: a command once run as root could have left a folder the app can't write in.
  for d in "$DATA" "$BACKUPS"; do
    find "$d" -xdev \( ! -user tabberhealth -o ! -group tabberhealth \) -exec chown -h tabberhealth:tabberhealth {} + \
      || echo "tabberhealth: couldn't take ownership of everything in $d"
  done
  exec setpriv --reuid=tabberhealth --regid=tabberhealth --init-groups "$0" "$@"
fi

umask 077
# A database made before the app was renamed has its account and database called kinchart. Renamed once, here,
# while nothing else is connected: as another account for a moment, since an account can't rename itself.
rename_kinchart() {
  local q=(psql -h "$DATA/run" -d postgres -v ON_ERROR_STOP=1 -qtA)
  "${q[@]}" -U kinchart -c 'SELECT 1' >/dev/null 2>&1 || return 0
  echo "tabberhealth: renaming the database from its old name"
  "${q[@]}" -U kinchart -c "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tabberhealth_rename') THEN CREATE ROLE tabberhealth_rename SUPERUSER LOGIN; END IF; END \$\$"
  "${q[@]}" -U tabberhealth_rename -c 'ALTER ROLE kinchart RENAME TO tabberhealth'
  if [ "$("${q[@]}" -U tabberhealth_rename -c "SELECT 1 FROM pg_database WHERE datname = 'kinchart'")" = 1 ]; then
    "${q[@]}" -U tabberhealth_rename -c 'ALTER DATABASE kinchart RENAME TO tabberhealth'
  fi
  "${q[@]}" -U tabberhealth -c 'DROP ROLE tabberhealth_rename'
}

if [ -z "${TABBERHEALTH_DATABASE_URL:-}" ]; then
  PGDATA="$DATA/db"
  export PGDATA
  mkdir -p "$DATA/run"
  if [ ! -s "$PGDATA/PG_VERSION" ]; then
    echo "tabberhealth: creating the database"
    initdb -U tabberhealth --auth=trust --encoding=UTF8 --locale=C.UTF-8 -D "$PGDATA" >/dev/null
  fi
  # Unix socket only: the database is never reachable from the network.
  pg_ctl -D "$PGDATA" -l "$DATA/postgres.log" -w \
    -o "-c listen_addresses='' -c unix_socket_directories='$DATA/run' -c shared_buffers=128MB" start >/dev/null
  rename_kinchart
  createdb -h "$DATA/run" -U tabberhealth tabberhealth 2>/dev/null || true
  trap 'pg_ctl -D "$PGDATA" -m fast stop >/dev/null 2>&1' EXIT INT TERM
fi

tabberhealth migrate
# A worker that dies, say out of memory on a huge report, comes back by itself. The web app and the database carry on.
( while true; do tabberhealth worker || true; echo "tabberhealth: the worker stopped; restarting it"; sleep 5; done ) &
tabberhealth serve &
wait -n
exit 1
