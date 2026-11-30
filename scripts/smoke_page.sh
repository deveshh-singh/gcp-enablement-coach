#!/usr/bin/env bash
# Checks the page Cloudflare serves: it loads, and its security headers are in place.
#
#   scripts/smoke_page.sh https://coach.devesh-singh.com
set -euo pipefail

site="${1:?usage: smoke_page.sh <site-url>}"
failures=0

check() {
  local name="$1"; shift
  if "$@" > /dev/null 2>&1; then echo "ok    $name"; else echo "FAIL  $name"; failures=$((failures + 1)); fi
}

headers=$(curl -fs -D - -o /dev/null "$site/")
page=$(curl -fs "$site/")
check "the page loads its script" grep -q 'src="/app.js"' <<< "$page"
check "the script is served" curl -fs "$site/app.js"
check "the privacy page is served" curl -fs "$site/privacy.html"
check "CSP is sent" grep -qi '^content-security-policy:' <<< "$headers"
check "CSP has no unsafe-inline" bash -c "grep -i '^content-security-policy' <<< \"\$0\" | grep -vq unsafe-inline" "$headers"
check "HSTS header" grep -qi '^strict-transport-security:' <<< "$headers"

if (( failures )); then echo "$failures check(s) failed"; exit 1; fi
echo "all checks passed"
