#!/bin/bash
# NOVA delivery smoke test: every surface the frontend depends on, both roles,
# plus the hidden-mode privacy matrix. Exits non-zero on any failure.
BASE="${BASE:-http://localhost:8000}"
PASS=0; FAIL=0
declare -a FAILURES

tok() { curl -s -X POST "$BASE/auth/login/" -H 'Content-Type: application/json' \
  -d "{\"username\":\"$1\",\"password\":\"$2\"}" | python3 -c "import sys,json;print(json.load(sys.stdin).get('access',''))"; }

check() { # name expected_code method path token [body]
  local name="$1" want="$2" method="$3" path="$4" token="$5" body="$6" got
  if [ "$method" = "GET" ]; then
    got=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $token" "$BASE$path")
  else
    got=$(curl -s -o /dev/null -w '%{http_code}' -X "$method" -H "Authorization: Bearer $token" \
      -H 'Content-Type: application/json' -d "${body:-{\}}" "$BASE$path")
  fi
  if [ "$got" = "$want" ]; then PASS=$((PASS+1)); printf '  ✓ %-52s %s\n' "$name" "$got"
  else FAIL=$((FAIL+1)); FAILURES+=("$name (want $want, got $got)"); printf '  ✗ %-52s %s (want %s)\n' "$name" "$got" "$want"; fi
}

haskeys() { # name path token key...
  local name="$1" path="$2" token="$3"; shift 3
  local json; json=$(curl -s -H "Authorization: Bearer $token" "$BASE$path")
  local missing; missing=$(python3 -c "
import json,sys
try: d=json.loads(sys.argv[1])
except Exception as e: print('unparseable'); raise SystemExit
print(','.join(k for k in sys.argv[2:] if k not in d))" "$json" "$@")
  if [ -z "$missing" ]; then PASS=$((PASS+1)); printf '  ✓ %-52s keys ok\n' "$name"
  else FAIL=$((FAIL+1)); FAILURES+=("$name missing keys: $missing"); printf '  ✗ %-52s missing: %s\n' "$name" "$missing"; fi
}

ADMIN=$(tok nova-admin nova-admin-2026)
MEMBER=$(tok nova-member nova-member-2026)
[ -z "$ADMIN" ] && { echo "FATAL: could not log in as nova-admin"; exit 1; }

echo "== public =="
check "GET /config/ without token"            200 GET "/config/" ""
haskeys "config payload"                      "/config/" "" brand theme agent locales features cdn_base

echo "== auth =="
check "anonymous /movies/ is rejected"        401 GET "/movies/" ""
check "member /profile/"                      200 GET "/profile/" "$MEMBER"

echo "== catalogue =="
check "movies list"                           200 GET "/movies/?page=1" "$MEMBER"
check "genres"                                200 GET "/genres/" "$MEMBER"
check "tags"                                  200 GET "/tags/?page=1" "$MEMBER"
check "contents menu"                         200 GET "/contents/menu/" "$MEMBER"
check "contents all"                          200 GET "/contents/all/?page=1" "$MEMBER"
check "playlists"                             200 GET "/playlists/" "$MEMBER"
check "watchlist"                             200 GET "/watchlist/" "$MEMBER"

echo "== home feed =="
haskeys "feed envelope"                       "/home/feed/" "$MEMBER" version generated_at rails extra_rails coverage

echo "== search =="
haskeys "search envelope"                     "/search/?search=the" "$MEMBER" results count page page_size total_pages has_next has_previous next previous
haskeys "suggest envelope"                    "/search/suggest/?q=mat" "$MEMBER" suggestions
check "search ordering=title"                 200 GET "/search/?ordering=title" "$MEMBER"

echo "== discovery =="
haskeys "coverage"                            "/discovery/coverage/" "$MEMBER" overall libraries least_explored_genres
haskeys "explore"                             "/discovery/explore/?limit=5" "$MEMBER" deck
haskeys "surprise"                            "/discovery/surprise/" "$MEMBER" pick reason reason_tag
haskeys "hidden gems"                         "/discovery/hidden-gems/?limit=5" "$MEMBER" results
haskeys "browse rail"                         "/browse/hidden_gems/?page=1" "$MEMBER" id title results count page total_pages
check "browse unknown rail is 404"            404 GET "/browse/nope/" "$MEMBER"

echo "== signals =="
check "signals batch"                         200 POST "/signals/" "$MEMBER" '{"signals":[]}'
check "impressions"                           200 POST "/signals/impressions/" "$MEMBER" '{"hashes":[],"surface":"explore"}'

echo "== hidden-mode privacy matrix =="
HIDDEN_HASH=$(curl -s -H "Authorization: Bearer $ADMIN" "$BASE/movies/?page=1&hidden=true" | \
  python3 -c "import sys,json;r=json.load(sys.stdin)['results'];print(r[0]['hash'] if r else '')")
PUBLIC_HASH=$(curl -s -H "Authorization: Bearer $MEMBER" "$BASE/movies/?page=1" | \
  python3 -c "import sys,json;r=json.load(sys.stdin)['results'];print(r[0]['hash'] if r else '')")
if [ -n "$HIDDEN_HASH" ] && [ -n "$PUBLIC_HASH" ]; then
  check "member cannot read hidden movie"       404 GET "/movies/$HIDDEN_HASH/" "$MEMBER"
  check "member cannot read it even asking"      404 GET "/movies/$HIDDEN_HASH/?hidden=true" "$MEMBER"
  check "member cannot save progress on hidden"  404 POST "/movies/progress/" "$MEMBER" "{\"hash\":\"$HIDDEN_HASH\",\"time\":10}"
  check "admin in hidden mode reads hidden"      200 GET "/movies/$HIDDEN_HASH/?hidden=true" "$ADMIN"
  check "admin in hidden mode 404s on public"    404 GET "/movies/$PUBLIC_HASH/?hidden=true" "$ADMIN"
  check "admin in normal mode reads public"       200 GET "/movies/$PUBLIC_HASH/" "$ADMIN"
  check "admin in normal mode 404s on hidden"     404 GET "/movies/$HIDDEN_HASH/" "$ADMIN"
  LEAK=$(curl -s -H "Authorization: Bearer $MEMBER" "$BASE/movies/?page=1" | grep -c "$HIDDEN_HASH")
  if [ "$LEAK" = "0" ]; then PASS=$((PASS+1)); printf '  ✓ %-52s absent\n' "hidden hash absent from member listing"
  else FAIL=$((FAIL+1)); FAILURES+=("hidden hash leaked into member listing"); printf '  ✗ hidden hash LEAKED into member listing\n'; fi
else
  echo "  ! skipped (no hidden or public sample in the database)"
fi

echo
echo "======================================"
echo " passed: $PASS   failed: $FAIL"
for f in "${FAILURES[@]}"; do echo "   - $f"; done
echo "======================================"
[ "$FAIL" -eq 0 ]
