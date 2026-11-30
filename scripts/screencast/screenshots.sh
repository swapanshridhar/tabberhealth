#!/bin/bash
# README screenshots into docs/media, from a TabberHealth that has the demo family (after record-deploy.sh).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
[ -d "$HERE/node_modules/playwright" ] || (cd "$HERE" && npm install --no-save playwright@1.56.1 && npx playwright install chromium)
PDF=$(mktemp -d)/mom-report.pdf
docker exec tabberhealth python -c "
from datetime import date
from tabberhealth.demo import reports as R
data, _ = R.us_report(R.MOM, date(2026, 10, 30), {'tsh': 3.1, 'hemoglobin': 11.6, 'creatinine': 0.9, 'glucose_fasting': 97})
open('/tmp/mom-report.pdf', 'wb').write(data)"
docker cp tabberhealth:/tmp/mom-report.pdf "$PDF"
cd "$HERE" && OUT="$REPO/docs/media" WRONG_PERSON_PDF="$PDF" TABBERHEALTH_PASSWORD="${TABBERHEALTH_PASSWORD:-a long made-up password}" node screenshots.mjs
