#!/usr/bin/env bash
# Smoke test a deployment (local production image or Render).
#   SMOKE_USERNAME=admin SMOKE_PASSWORD='...' scripts/smoke.sh https://your-app.onrender.com
# The password is read from the environment and never printed. Run it last: the final check uses up
# the login rate limit (5 attempts per minute) for this IP for a minute.
set -uo pipefail

BASE_URL="${1:?usage: scripts/smoke.sh BASE_URL}"
BASE_URL="${BASE_URL%/}"
USERNAME="${SMOKE_USERNAME:-admin}"
PASSWORD="${SMOKE_PASSWORD:?set SMOKE_PASSWORD}"

JAR="$(mktemp)"
BODY="$(mktemp)"
trap 'rm -f "$JAR" "$BODY"' EXIT
FAILED=0

pass() { printf '  ok    %s\n' "$1"; }
fail() { printf '  FAIL  %s\n' "$1"; FAILED=1; }

# status, content-type of GET $1 (extra curl args after it); body in $BODY
get() {
  local path="$1"; shift
  curl -sS -o "$BODY" -w '%{http_code} %{content_type}' --max-time 90 "$@" "$BASE_URL$path"
}

json_escape() {
  local s="${1//\\/\\\\}"
  s="${s//\"/\\\"}"
  printf '%s' "$s"
}

login_status() {
  # The body goes through stdin (--data @-), so the password never appears in the process list.
  printf '{"username":"%s","password":"%s"}' "$(json_escape "$USERNAME")" "$(json_escape "$1")" |
    curl -sS -o /dev/null -w '%{http_code}' --max-time 30 -c "$JAR" -H 'Content-Type: application/json' \
      --data @- "$BASE_URL/auth/login"
}

echo "Smoke test: $BASE_URL"

read -r code type <<<"$(get /health)"
if [[ "$code" == 200 ]] && grep -q '"status":"ok"' "$BODY"; then pass "/health ok"; else fail "/health -> $code $(head -c 200 "$BODY")"; fi

read -r code type <<<"$(get /)"
if [[ "$code" == 200 && "$type" == text/html* ]] && grep -qi '<div id="root">' "$BODY"; then pass "/ returns the SPA (HTML)"; else fail "/ -> $code $type"; fi

read -r code type <<<"$(get '/flakiness?range=90d')"
if [[ "$code" == 200 && "$type" == text/html* ]]; then pass "deep link /flakiness?range=90d returns the SPA"; else fail "deep link -> $code $type"; fi

asset="$(grep -o '/assets/[^"]*\.js' "$BODY" | head -1)"
if [[ -n "$asset" ]]; then
  cache="$(curl -sS -o /dev/null -D - --max-time 30 "$BASE_URL$asset" | tr -d '\r' | grep -i '^cache-control:' || true)"
  if [[ "$cache" == *immutable* ]]; then pass "hashed asset is cached immutable"; else fail "asset cache header: $cache"; fi
fi

headers="$(curl -sS -o /dev/null -D - --max-time 30 "$BASE_URL/" | tr -d '\r')"
for h in content-security-policy x-content-type-options referrer-policy x-frame-options strict-transport-security; do
  if grep -qi "^$h:" <<<"$headers"; then pass "header $h"; else fail "missing header $h"; fi
done

read -r code type <<<"$(get /api/snapshot)"
if [[ "$code" == 401 ]]; then pass "/api/snapshot is 401 without login"; else fail "/api/snapshot without login -> $code"; fi

code="$(login_status "$PASSWORD")"
if [[ "$code" == 200 ]]; then pass "login works"; else fail "login -> $code"; fi

read -r code type <<<"$(get /api/snapshot -b "$JAR")"
if [[ "$code" == 200 && "$type" == application/json* ]]; then pass "/api/snapshot is 200 with the session cookie"; else fail "/api/snapshot with cookie -> $code"; fi

for path in /docs /openapi.json /redoc; do
  read -r code type <<<"$(get "$path")"
  if [[ "$code" == 404 && "$type" == application/json* ]]; then pass "$path is blocked (JSON 404)"; else fail "$path -> $code $type"; fi
done

read -r code type <<<"$(get /api/this/does/not/exist -b "$JAR")"
if [[ "$code" == 404 && "$type" == application/json* ]]; then pass "unknown /api path is a JSON 404, not HTML"; else fail "unknown /api path -> $code $type"; fi

codes=()
for _ in 1 2 3 4 5 6; do codes+=("$(login_status 'definitely-not-the-password')"); done
retry="$(curl -sS -o /dev/null -D - --max-time 30 -H 'Content-Type: application/json' \
  --data '{"username":"x","password":"y"}' "$BASE_URL/auth/login" | tr -d '\r' | grep -i '^retry-after:' || true)"
if [[ "${codes[5]}" == 429 && -n "$retry" ]]; then
  pass "6 wrong logins -> 429 with ${retry,,} (codes: ${codes[*]})"
else
  fail "rate limit: codes ${codes[*]}, ${retry:-no Retry-After}"
fi

if [[ "$FAILED" == 0 ]]; then echo "All smoke checks passed."; else echo "Smoke test FAILED."; fi
exit "$FAILED"
