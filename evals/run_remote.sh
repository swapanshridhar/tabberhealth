#!/bin/bash
# Ask, limits and the scanned reports against an AI served elsewhere, using only made-up data,
# from the same demo container as run.sh. One round, as this is someone else's shared machine.
#
#   evals/run_remote.sh OUTDIR BASE_URL MODEL KEYFILE [HH:MM]
#
# HH:MM waits for that time first, and skips the run if it's over half an hour late. KEYFILE holds the API key and is removed afterwards. The container's
# AI settings are put back at the end, even if the run is interrupted.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$1 BASE=$2 MODEL=$3 KEYFILE=$4 START=${5:-}
mkdir -p "$OUT"
exec > >(tee -a "$OUT/run.log") 2>&1

caffeinate -dimsu -w $$ &
if [ -n "$START" ]; then
  at=$(date -j -f '%H:%M:%S' "$START:00" +%s)
  [ "$at" -gt "$(date +%s)" ] || at=$((at + 86400))
  echo "$(date '+%F %T') waiting until $(date -r "$at" '+%F %T')"
  until [ "$(date +%s)" -ge "$at" ]; do sleep 20; done
  if [ "$(date +%s)" -gt $((at + 1800)) ]; then  # the Mac slept through it: not at some other hour on a shared machine
    rm -f "$KEYFILE"
    echo "$(date '+%F %T') too late to start, skipped, key file removed"
    exit 1
  fi
fi

ENVFILE=$(mktemp)  # so the key isn't on a command line
chmod 600 "$ENVFILE"
printf 'EVAL_BASE_URL=%s\nEVAL_API_KEY=%s\n' "$BASE" "$(cat "$KEYFILE")" > "$ENVFILE"
RUN=(docker exec --env-file "$ENVFILE" tabberhealth python /data/evals/code/run_model.py)
docker exec tabberhealth sh -c 'rm -rf /data/evals/out /data/evals/remote; mkdir -p /data/evals/code /data/evals/out /data/evals/remote/talk /data/evals/remote/scans'
for f in suites.py run_model.py public.py; do docker cp "$HERE/$f" tabberhealth:/data/evals/code/ >/dev/null; done
"${RUN[@]}" --save /data/evals/out
cleanup() {
  "${RUN[@]}" --restore /data/evals/out
  docker cp tabberhealth:/data/evals/remote/. "$OUT/" >/dev/null 2>&1
  rm -f "$ENVFILE" "$KEYFILE"
  echo "$(date '+%F %T') done, key file removed"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

python3 - "$OUT/run.json" "$BASE" "$MODEL" "$(git -C "$HERE" rev-parse --short HEAD)" <<'PY'
import json, sys, time
json.dump({"base_url": sys.argv[2], "model": sys.argv[3], "commit": sys.argv[4], "started": time.strftime("%F %T")}, open(sys.argv[1], "w"), indent=1)
PY
echo "$(date '+%F %T') == Ask, limits and harder questions"
"${RUN[@]}" --talk "$MODEL" 1 /data/evals/remote/talk
echo "$(date '+%F %T') == scanned reports"
"${RUN[@]}" --scans "$MODEL" 1 /data/evals/remote/scans
