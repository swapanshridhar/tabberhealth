#!/bin/bash
# Restore an encrypted TabberHealth backup into an empty /data.
# Usage: tabberhealth-restore /backups/tabberhealth-YYYYMMDD-HHMMSS.tar.age
# The passphrase comes from TABBERHEALTH_RESTORE_PASSPHRASE (never a command-line argument).
set -eu
FILE="${1:?which backup file?}"
DATA="${TABBERHEALTH_DATA_DIR:-/data}"

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DATA"
  chown -R tabberhealth:tabberhealth "$DATA"
  exec setpriv --reuid=tabberhealth --regid=tabberhealth --init-groups "$0" "$@"
fi

umask 077
PGDATA="$DATA/db"
export PGDATA
mkdir -p "$DATA/run"
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  initdb -U tabberhealth --auth=trust --encoding=UTF8 --locale=C.UTF-8 -D "$PGDATA" >/dev/null
fi
pg_ctl -D "$PGDATA" -l "$DATA/postgres.log" -w -o "-c listen_addresses='' -c unix_socket_directories='$DATA/run'" start >/dev/null
trap 'pg_ctl -D "$PGDATA" -m fast stop >/dev/null 2>&1' EXIT
createdb -h "$DATA/run" -U tabberhealth tabberhealth 2>/dev/null || true
tabberhealth restore "$FILE"
tabberhealth migrate
echo "Restored. Start TabberHealth normally."
