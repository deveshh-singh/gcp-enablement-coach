#!/usr/bin/env bash
# Checks a deployed API the way a visitor and an attacker would, in under a minute.
# Makes no model calls, so it costs nothing and can run on every deploy.
#
#   scripts/smoke.sh https://coach-api-....run.app [expected-version]
set -euo pipefail

base="${1:?usage: smoke.sh <api-url> [expected-version]}"
expected="${2:-}"
failures=0

check() {
  local name="$1"; shift
  if "$@" > /dev/null 2>&1; then echo "ok    $name"; else echo "FAIL  $name"; failures=$((failures + 1)); fi
}

# A new revision can take a few seconds to answer its first request.
for _ in $(seq 1 20); do curl -fs "$base/api/health" > /dev/null && break; sleep 3; done

health=$(curl -fs "$base/api/health")
echo "health: $health"
if [[ -n "$expected" ]]; then
  check "runs version $expected" grep -q "\"version\":\"$expected\"" <<< "$health"
fi
check "ready (Firestore answers)" curl -fs "$base/api/ready"

sample=$(curl -fs "$base/api/samples/google-cloud-basics")
check "a sample quiz has 5 questions" test "$(jq '.questions | length' <<< "$sample")" = 5
check "the sample sends no answers" test "$(jq '[.questions[] | has("answer")] | any' <<< "$sample")" = false

answers='{"quiz_id":"google-cloud-basics","answers":[null,null,null,null,null]}'
graded=$(curl -fs -X POST "$base/api/grade" -H 'content-type: application/json' -d "$answers")
check "grading returns a score out of 5" test "$(jq .total <<< "$graded")" = 5

status() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
check "own material needs sign-in" test "$(status -X POST "$base/api/quiz/text" -H 'content-type: application/json' -d '{"text":"x"}')" = 401
check "a forged token is refused" test "$(status -X POST "$base/api/quiz/text" -H 'authorization: Bearer forged' -H 'content-type: application/json' -d '{"text":"x"}')" = 401

headers=$(curl -fs -D - -o /dev/null "$base/api/health")
check "HSTS header" grep -qi '^strict-transport-security: max-age=31536000' <<< "$headers"
check "CSP has no unsafe-inline" bash -c "grep -i '^content-security-policy' <<< \"\$0\" | grep -vq unsafe-inline" "$headers"
check "request ID header" grep -qi '^x-request-id: ' <<< "$headers"

if (( failures )); then echo "$failures check(s) failed"; exit 1; fi
echo "all checks passed"
