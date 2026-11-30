#!/bin/bash
# TabberHealth is public: nothing personal, no health data and no secrets may be
# committed. Checks every file in the git index (what the next commit holds).
# Runs in CI and as the pre-commit hook (git config core.hooksPath .githooks).
#
# Words that identify you (your family's names, your domain, host names) go in
# a file outside the repo, one per line, so the list itself is never public:
#   ${TABBERHEALTH_PRIVATE_WORDS:-~/.config/tabberhealth/private-words}
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
fail=0
say() { echo "check-public: $*" >&2; fail=1; }
skip=(':!scripts/check-public.sh' ':!web/package-lock.json' ':!web/pnpm-lock.yaml' ':!backend/uv.lock')

# 1. Documents, photos, databases and backups: real records look like these.
bad_files=$(git ls-files --cached | grep -iE '(^|/)(data|backups|inbox|ollama)/|\.(pdf|jpe?g|png|heic|heif|gif|webp|tiff?|dcm|hl7|age|db|sqlite3?|dump|csv|tsv|xlsx?|docx?|zip|tar|gz)$' \
  | grep -vE '^web/public/|^docs/media/[a-z0-9-]+\.png$|^e2e/fixtures/[a-z0-9-]+\.(pdf|png)$' || true)  # docs/media: screenshots of the made-up demo family; e2e/fixtures: made-up reports, from make_fixtures.py
[ -n "$bad_files" ] && say "files that look like records or data (generate test files in code instead):"$'\n'"$bad_files"

# 2. Email addresses other than placeholders.
emails=$(git grep --cached -n -I -E '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' -- "${skip[@]}" \
  | grep -vE '@(example\.(com|org|net)|users\.noreply\.github\.com|anthropic\.com)' \
  | grep -E '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' || true)
[ -n "$emails" ] && say "email addresses (use you@example.com):"$'\n'"$emails"

# 3. Home-network addresses other than the usual documentation ones.
ips=$(git grep --cached -n -I -E '(^|[^0-9.])(192\.168\.([02-9]|[1-9][0-9]+)\.[0-9]+|10\.([1-9][0-9]*\.[0-9]+|0\.[1-9][0-9]*)\.[0-9]+)([^0-9]|$)' -- "${skip[@]}" || true)
[ -n "$ips" ] && say "home-network addresses (use 192.168.1.x or 10.0.0.x):"$'\n'"$ips"

# 4. Keys and tokens.
keys=$(git grep --cached -n -I -E 'sk-[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9_-]{10,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_|AKIA[0-9A-Z]{16}|xox[abp]-|AGE-SECRET-KEY-1|-----BEGIN [A-Z ]*PRIVATE KEY' -- "${skip[@]}" || true)
[ -n "$keys" ] && say "keys or tokens:"$'\n'"$keys"

# 5. Your own words, from the private list.
words="${TABBERHEALTH_PRIVATE_WORDS:-$HOME/.config/tabberhealth/private-words}"
if [ -f "$words" ]; then
  while IFS= read -r w; do
    w="${w%%#*}"; w="$(echo "$w" | xargs)"; [ -z "$w" ] && continue
    hits=$(git grep --cached -n -I -i -F -e "$w" -- "${skip[@]}" || true)
    [ -n "$hits" ] && say "a word from your private list:"$'\n'"$hits"
  done < "$words"
fi

[ $fail -eq 0 ] && echo "check-public: nothing personal found" >&2
exit $fail
