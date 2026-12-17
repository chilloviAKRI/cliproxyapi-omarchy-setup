#!/usr/bin/env bash
set -euo pipefail
BASE="$(cd "$(dirname "$0")" && pwd)"
URL="${1:-https://sub.luchshiyvpnxbot.online/b519ba900}"
BOOTSTRAP_SOCKS="${BOOTSTRAP_SOCKS:-socks5h://USER:PASS@HOST:PORT}"
OUT="$BASE/subscription.txt"
TMP="$(mktemp)"
curl -fsSL --proxy "$BOOTSTRAP_SOCKS" "$URL" -o "$TMP"
if base64 -d "$TMP" > "$TMP.decoded" 2>/dev/null && grep -qE '^(vless|vmess|trojan|ss|ssr)://' "$TMP.decoded"; then
  mv "$TMP.decoded" "$OUT"
else
  mv "$TMP" "$OUT"
fi
rm -f "$TMP"
echo "saved $OUT ($(wc -l < "$OUT") lines)"
