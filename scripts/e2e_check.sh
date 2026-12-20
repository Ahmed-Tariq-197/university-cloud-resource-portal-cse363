#!/usr/bin/env bash
# e2e_check.sh — repeatable end-to-end verification against a running stack.
#
# Inputs : BASE_URL (default http://127.0.0.1:${WEB_PORT:-80}) and REQUIRED
#          credentials via environment — never hardcoded here:
#            STUDENT_EMAIL (default alice@student.example)  STUDENT_PASSWORD (required)
#            ADMIN_EMAIL   (default admin@example.edu)      ADMIN_PASSWORD   (required)
#            SERVER_ID     (default 1) — an available simulated server to book
# Output : human-readable transcript of the golden-path workflow and the
#          isolation checks; exit code 0 only if every step succeeded.
# Usage  : STUDENT_PASSWORD=... ADMIN_PASSWORD=... ./scripts/e2e_check.sh \
#            > docs/evidence/t1_http_workflow.txt
#
# NOTE: this script only READS and creates a booking; it never deletes AWS or
# Docker resources, so it is safe to run repeatedly. Passwords are sent in
# POST bodies only and never echoed.
set -u
BASE="${BASE_URL:-http://127.0.0.1:${WEB_PORT:-80}}"
STUDENT_EMAIL="${STUDENT_EMAIL:-alice@student.example}"
ADMIN_EMAIL="${ADMIN_EMAIL:-admin@example.edu}"
SERVER_ID="${SERVER_ID:-1}"
: "${STUDENT_PASSWORD:?Set STUDENT_PASSWORD in the environment (seeded student password)}"
: "${ADMIN_PASSWORD:?Set ADMIN_PASSWORD in the environment (seeded admin password)}"
FAIL=0

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

csrf() { # $1 = url, $2 = cookie jar
  curl -s -b "$2" -c "$2" "$1" | tr '\n' ' ' \
    | grep -o 'name="csrf_token"[^>]*value="[^"]*"' | head -1 \
    | sed 's/.*value="//;s/"$//'
}

step() { echo; echo "### $1"; }

step "target: $BASE (no credentials are printed)"
step "health endpoint"
curl -sf "$BASE/healthz" && echo " OK" || { echo "FAIL: healthz is unreachable at $BASE"; exit 1; }

step "student login ($STUDENT_EMAIL)"
JAR_S="$tmpdir/student"
TOKEN=$(csrf "$BASE/login" "$JAR_S")
CODE=$(curl -s -b "$JAR_S" -c "$JAR_S" -o /dev/null -w "%{http_code}" \
  --data-urlencode "csrf_token=$TOKEN" \
  --data-urlencode "email=$STUDENT_EMAIL" \
  --data-urlencode "password=$STUDENT_PASSWORD" "$BASE/login")
[ "$CODE" = "302" ] || { echo "FAIL: login returned $CODE"; FAIL=1; }
echo "login -> $CODE (302 expected)"

step "student creates a booking request (server $SERVER_ID)"
# Use a future UTC window: the service rejects a start earlier than now.
START_TIME=$(python3 -c 'from datetime import datetime,timedelta,timezone; d=(datetime.now(timezone.utc)+timedelta(days=2)).replace(hour=9,minute=0,second=0,microsecond=0); print(d.strftime("%Y-%m-%dT%H:%M"))')
END_TIME=$(python3 -c 'from datetime import datetime,timedelta,timezone; d=(datetime.now(timezone.utc)+timedelta(days=2)).replace(hour=12,minute=0,second=0,microsecond=0); print(d.strftime("%Y-%m-%dT%H:%M"))')
TOKEN=$(csrf "$BASE/student/bookings/new/$SERVER_ID" "$JAR_S")
LOCATION=$(curl -s -b "$JAR_S" -c "$JAR_S" -D - -o /dev/null \
  --data-urlencode "csrf_token=$TOKEN" \
  --data-urlencode "server_id=$SERVER_ID" \
  --data-urlencode "start_time=$START_TIME" \
  --data-urlencode "end_time=$END_TIME" \
  --data-urlencode "purpose=Simulation for CS210 coursework" \
  "$BASE/student/bookings/new/$SERVER_ID" | tr -d '\r' \
  | grep -i '^location:' | head -1)
BOOKING_ID=$(printf '%s' "$LOCATION" | sed -n 's~.*bookings/\([0-9]\{1,\}\).*~\1~p')
[ -n "$BOOKING_ID" ] || { echo "FAIL: could not parse booking id from redirect: ${LOCATION:-<none>}"; exit 1; }
echo "booking created -> id $BOOKING_ID (parsed from Location header)"

step "admin login ($ADMIN_EMAIL)"
JAR_A="$tmpdir/admin"
TOKEN=$(csrf "$BASE/login" "$JAR_A")
CODE=$(curl -s -b "$JAR_A" -c "$JAR_A" -o /dev/null -w "%{http_code}" \
  --data-urlencode "csrf_token=$TOKEN" \
  --data-urlencode "email=$ADMIN_EMAIL" \
  --data-urlencode "password=$ADMIN_PASSWORD" "$BASE/login")
[ "$CODE" = "302" ] || { echo "FAIL: admin login returned $CODE"; FAIL=1; }
echo "admin login -> $CODE"

step "admin approves booking #$BOOKING_ID"
TOKEN=$(csrf "$BASE/admin/bookings/$BOOKING_ID" "$JAR_A")
CODE=$(curl -s -b "$JAR_A" -c "$JAR_A" -o /dev/null -w "%{http_code}" \
  --data-urlencode "csrf_token=$TOKEN" \
  --data-urlencode "note=Approved during scripted check" \
  "$BASE/admin/bookings/$BOOKING_ID/approve")
[ "$CODE" = "302" ] || { echo "FAIL: approve returned $CODE"; FAIL=1; }
echo "approve POST -> $CODE"

step "isolation: student cannot reach admin pages"
CODE=$(curl -s -b "$JAR_S" -o /dev/null -w "%{http_code}" "$BASE/admin/dashboard")
[ "$CODE" = "403" ] || { echo "FAIL: student on /admin got $CODE (403 expected)"; FAIL=1; }
echo "student GET /admin/dashboard -> $CODE"

step "isolation: other student cannot read $STUDENT_EMAIL's booking #$BOOKING_ID"
JAR_B="$tmpdir/bob"
TOKEN=$(csrf "$BASE/login" "$JAR_B")
curl -s -b "$JAR_B" -c "$JAR_B" -o /dev/null \
  --data-urlencode "csrf_token=$TOKEN" \
  --data-urlencode "email=bob@student.example" \
  --data-urlencode "password=$STUDENT_PASSWORD" "$BASE/login"
CODE=$(curl -s -b "$JAR_B" -o /dev/null -w "%{http_code}" "$BASE/student/bookings/$BOOKING_ID")
[ "$CODE" = "404" ] || { echo "FAIL: bob on alice's booking got $CODE (404 expected)"; FAIL=1; }
echo "bob GET /student/bookings/$BOOKING_ID -> $CODE"

echo
if [ "$FAIL" -eq 0 ]; then echo "E2E CHECK: ALL STEPS PASSED"; else echo "E2E CHECK: FAILURES PRESENT"; fi
exit "$FAIL"
