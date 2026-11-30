#!/bin/bash
# Record the deploy video from an empty folder: terminal, browser, terminal, joined into out/deploy.mp4.
# The TabberHealth it starts stays running afterwards, with the demo family, for screenshots.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=${OUT:-$HERE/out}
WORK=${WORK:-$(mktemp -d)}
mkdir -p "$OUT"
cp "$REPO/compose.yaml" "$WORK/"
(cd "$WORK" && docker compose down >/dev/null 2>&1; rm -rf "$WORK/data" "$WORK/backups")
[ -d "$HERE/node_modules/playwright" ] || (cd "$HERE" && npm install --no-save playwright@1.56.1 && npx playwright install chromium)
for t in deploy-start deploy-demo; do sed "s#WORKDIR#$WORK#" "$HERE/$t.tape" > "$OUT/$t.tape"; done

(cd "$OUT" && vhs deploy-start.tape)
CODE=$(docker exec tabberhealth tabberhealth setup-code)
(cd "$HERE" && OUT="$OUT" SETUP_CODE="$CODE" node deploy-browser.mjs)
(cd "$OUT" && vhs deploy-demo.tape)
python3 "$HERE/assemble.py" "$OUT"
echo "TabberHealth is still running from $WORK (stop it with: cd $WORK && docker compose down)"
