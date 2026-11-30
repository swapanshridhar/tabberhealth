#!/bin/bash
# Run TabberHealth's evals (suites.py) against this machine's Ollama, one model at
# a time, using only made-up data: a TabberHealth container named "tabberhealth"
# running the demo (see scripts/screencast/README.md).
#
#   evals/run.sh OUTDIR [model[+vision] ...]
#   EVAL_ONLY=scans evals/run.sh OUTDIR ...   (only the scanned reports, no summary)
#   EVAL_ONLY=talk evals/run.sh OUTDIR ...    (only Ask and limits, no summary)
#
# "+vision" (e.g. gemma3:12b+vision) also makes the model the model for
# photos, which adds the photos suite. Each model this script downloads is
# removed again when its turn is over, so disk use never grows by more than
# one model; models that were already here are left alone. The container's
# AI settings are put back at the end, even if the run is interrupted.
# Results: OUTDIR/<model>.json, OUTDIR/run.json, then `python3 evals/report.py OUTDIR`.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${1:?usage: run.sh OUTDIR [model[+vision] ...]}
shift
MODELS=("$@")
[ ${#MODELS[@]} -gt 0 ] || MODELS=(qwen2.5:7b-instruct)
MIN_FREE_GB=12   # never let a download leave less than this free
mkdir -p "$OUT"
LOG="$OUT/run.log"
exec > >(tee -a "$LOG") 2>&1

# what this was run on, for the write-up
python3 - "$OUT/run.json" <<EOF
import json, subprocess, sys
sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout.strip()
json.dump({"machine": sh("sysctl -n machdep.cpu.brand_string"), "memory_gb": int(sh("sysctl -n hw.memsize")) // 2**30,
           "os": sh("sw_vers -productVersion"), "ollama": sh("ollama --version 2>/dev/null").splitlines()[0].split()[-1],
           "image": sh("docker inspect tabberhealth --format '{{.Config.Image}} {{.Image}}'"),
           "commit": sh("git -C '$HERE' rev-parse --short HEAD"), "started": sh("date '+%F %T'")}, open(sys.argv[1], "w"), indent=1)
EOF

ollama list | awk 'NR>1 {print $1}' > "$OUT/models-before.txt"
docker exec tabberhealth mkdir -p /data/evals/code /data/evals/out
docker cp "$HERE/suites.py" tabberhealth:/data/evals/code/ >/dev/null
docker cp "$HERE/run_model.py" tabberhealth:/data/evals/code/ >/dev/null
docker cp "$HERE/public.py" tabberhealth:/data/evals/code/ >/dev/null
RUN=(docker exec tabberhealth python /data/evals/code/run_model.py)
"${RUN[@]}" --save /data/evals/out
CURRENT=""
cleanup() {
  [ -n "$CURRENT" ] && ! grep -qx "$CURRENT" "$OUT/models-before.txt" && ollama rm "$CURRENT" >/dev/null 2>&1
  "${RUN[@]}" --restore /data/evals/out
  docker cp tabberhealth:/data/evals/out/. "$OUT/" >/dev/null 2>&1
  ollama list | awk 'NR>1 {print $1}' > "$OUT/models-after.txt"
  if diff -q "$OUT/models-before.txt" "$OUT/models-after.txt" >/dev/null; then
    echo "$(date '+%F %T') models on this Mac are as before"
  else
    echo "$(date '+%F %T') models differ from before:"; diff "$OUT/models-before.txt" "$OUT/models-after.txt"
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM   # stopped by hand: still clean up

# keep the Mac awake for as long as this runs
caffeinate -dimsu -w $$ &

size_gb() {  # download size of a model from the Ollama registry
  local n=${1%%:*} t=${1#*:}
  curl -s --retry 3 -m 60 -H "Accept: application/vnd.docker.distribution.manifest.v2+json" \
    "https://registry.ollama.ai/v2/library/$n/manifests/$t" |
    python3 -c "import sys,json; print(int(sum(l['size'] for l in json.load(sys.stdin)['layers'])/1e9)+1)"
}
free_gb() { df -g / | awk 'NR==2 {print $4}'; }
pull() {  # the registry drops connections: a retry carries on from where the download stopped
  local i
  for i in 1 2 3 4 5 6; do
    ollama pull "$1" 2>&1 | tail -1 | cut -c1-200
    [ "${PIPESTATUS[0]}" -eq 0 ] && return 0
    sleep 120
  done
  return 1
}

ONLY=${EVAL_ONLY:+--$EVAL_ONLY}
if [ -z "$ONLY" ] && [ ! -s "$OUT/rules.json" ]; then
  echo "$(date '+%F %T') == built-in rules"
  "${RUN[@]}" --rules /data/evals/out
fi

for spec in "${MODELS[@]}" "${MODELS[@]}"; do   # twice: a model whose download failed gets a second turn
  m=${spec%+vision}
  vision=0; [ "$spec" != "$m" ] && vision=1
  f="$OUT/$(echo "$m" | tr ':/' '__').json"
  [ -s "$f" ] && continue
  echo "$(date '+%F %T') == $m (photos: $vision)"
  if ! grep -qx "$m" "$OUT/models-before.txt"; then
    need=$(( $(size_gb "$m") + MIN_FREE_GB ))
    if [ "$(free_gb)" -lt "$need" ]; then
      echo "skipped: needs ${need} GB free, have $(free_gb) GB"; continue
    fi
    CURRENT=$m
    pull "$m" || { echo "pull failed: $m"; CURRENT=""; continue; }
  fi
  ollama list | awk -v m="$m" '$1==m {print $3, $4}' > "$OUT/$(echo "$m" | tr ':/' '__').disk"
  # tags can move, so keep the ID of what was actually tested
  ollama list | awk -v m="$m" '$1==m {print $2}' > "$OUT/$(echo "$m" | tr ':/' '__').id"
  # how much memory it takes once loaded, sampled while it works
  ( sleep 120; ollama ps | awk -v m="$m" '$1==m {print $3, $4, $5, $6}' > "$OUT/$(echo "$m" | tr ':/' '__').loaded" ) &
  "${RUN[@]}" $ONLY "$m" "$vision" /data/evals/out
  docker cp tabberhealth:/data/evals/out/. "$OUT/" >/dev/null
  ollama stop "$m" >/dev/null 2>&1
  if [ "$CURRENT" = "$m" ]; then ollama rm "$m" >/dev/null; CURRENT=""; fi
done

docker cp tabberhealth:/data/evals/out/. "$OUT/" >/dev/null
[ -n "$ONLY" ] || { python3 "$HERE/report.py" "$OUT" > "$OUT/summary.md" && echo "$(date '+%F %T') wrote $OUT/summary.md"; }
echo "$(date '+%F %T') done"
