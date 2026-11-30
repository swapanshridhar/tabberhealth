#!/bin/bash
# The whole suite from nothing: dependencies, browsers, the image (global-setup.ts builds it), every project.
# Arguments go to Playwright, for example: e2e/run.sh --project=iphone tests/03-reports.spec.ts
set -euo pipefail
cd "$(dirname "$0")"
npm ci --no-audit --no-fund
npx playwright install chromium webkit
exec npx playwright test "$@"
