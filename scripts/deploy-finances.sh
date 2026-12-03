#!/usr/bin/env bash
# Stage generated reports from output/ (excluding _screens) and deploy them
# to the ledger-finances Cloudflare Worker defined in wrangler.toml.
#
# Requires: wrangler (https://developers.cloudflare.com/workers/wrangler/)
# Auth: wrangler login, or CLOUDFLARE_API_TOKEN in the environment.
# Optional: CLOUDFLARE_ACCOUNT_ID if wrangler cannot infer the account.
# Do not put account IDs or tokens in this repo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/output"
DEST="$ROOT/deploy/site"

if [[ ! -d "$SRC" ]]; then
  echo "No output/ directory found. Generate reports first." >&2
  exit 1
fi
if ! command -v wrangler >/dev/null 2>&1; then
  echo "wrangler is not on PATH. Install it and run wrangler login, or set CLOUDFLARE_API_TOKEN." >&2
  exit 1
fi

rm -rf "$DEST"
mkdir -p "$DEST"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --exclude '_screens' --exclude '_screens/' --exclude '._*' --exclude '.DS_Store' "$SRC"/ "$DEST"/
else
  # Fallback when rsync is unavailable.
  find "$SRC" -type f ! -name '._*' ! -name '.DS_Store' -print0 | while IFS= read -r -d '' f; do
    rel="${f#"$SRC"/}"
    case "$rel" in
      _screens|\_screens/*|_screens/*) continue ;;
    esac
    mkdir -p "$DEST/$(dirname "$rel")"
    cp "$f" "$DEST/$rel"
  done
fi

if [[ ! -f "$DEST/index.html" ]]; then
  echo "Staging failed: $DEST/index.html is missing." >&2
  exit 1
fi

cd "$ROOT"
exec wrangler deploy
