#!/usr/bin/env bash
# End-to-end check against a running `docker compose` stack:
# health, demo login, upload to S3, download link, access control, web page.
set -euo pipefail

API="${API_URL:-http://localhost:8000}"
WEB="${WEB_URL:-http://localhost:3000}"
PASSWORD="${DEMO_PASSWORD:-ChangeMe123!}"

json() { python3 -c "import json,sys; print(json.load(sys.stdin)$1)"; }

login() {
  curl -fsS "$API/api/v1/auth/login" -H 'Content-Type: application/json' \
    -d "{\"email\":\"$1\",\"password\":\"$PASSWORD\"}" | json "['access_token']"
}

echo "== health"
curl -fsS "$API/api/health" | json "['status']" | grep -qx healthy

echo "== login"
FINANCE=$(login finance@documind.vn)
HR=$(login hr@documind.vn)

echo "== upload"
TMP=$(mktemp -d)
printf 'Quy chế chi tiêu nội bộ 2026. Phụ cấp ăn trưa 900.000 đồng.' > "$TMP/quy-che.txt"
# Object storage may still be starting right after `compose up`; retry briefly.
DOC_ID=""
for attempt in $(seq 1 15); do
  if RESPONSE=$(curl -fsS "$API/api/v1/documents" -H "Authorization: Bearer $FINANCE" \
    -F title='Quy chế chi tiêu' -F document_type=policy -F "file=@$TMP/quy-che.txt"); then
    DOC_ID=$(echo "$RESPONSE" | json "['id']")
    break
  fi
  echo "upload attempt $attempt failed, retrying"; sleep 2
done
[ -n "$DOC_ID" ]

echo "== download link serves the original file"
URL=$(curl -fsS "$API/api/v1/documents/$DOC_ID/download" -H "Authorization: Bearer $FINANCE" | json "['url']")
curl -fsS "$URL" | grep -q 'Phụ cấp ăn trưa'

echo "== other departments cannot see it"
CODE=$(curl -s -o /dev/null -w '%{http_code}' "$API/api/v1/documents/$DOC_ID" -H "Authorization: Bearer $HR")
[ "$CODE" = "404" ]

echo "== sharing with HR lets HR read it"
HR_DEPT=$(curl -fsS "$API/api/v1/departments" -H "Authorization: Bearer $FINANCE" \
  | python3 -c "import json,sys; print(next(d['id'] for d in json.load(sys.stdin) if d['code']=='HR'))")
curl -fsS -X PUT "$API/api/v1/documents/$DOC_ID/sharing" -H "Authorization: Bearer $FINANCE" \
  -H 'Content-Type: application/json' -d "{\"department_ids\":[\"$HR_DEPT\"]}" > /dev/null
curl -fsS "$API/api/v1/documents/$DOC_ID" -H "Authorization: Bearer $HR" > /dev/null

echo "== logout revokes the token"
curl -fsS -X POST "$API/api/v1/auth/logout" -H "Authorization: Bearer $HR" > /dev/null
CODE=$(curl -s -o /dev/null -w '%{http_code}' "$API/api/v1/auth/me" -H "Authorization: Bearer $HR")
[ "$CODE" = "401" ]

echo "== anonymous upload is refused without reading it"
CODE=$(curl -s -o /dev/null -w '%{http_code}' "$API/api/v1/documents" -F title=x -F "file=@$TMP/quy-che.txt")
[ "$CODE" = "401" ]

echo "== oversized upload is refused without reading it"
CODE=$(curl -s -o /dev/null -w '%{http_code}' "$API/api/v1/documents" -H "Authorization: Bearer $FINANCE" \
  -H 'Content-Type: multipart/form-data; boundary=x' -H 'Content-Length: 999999999' --data-binary 'x')
[ "$CODE" = "413" ]

echo "== web (with security headers)"
curl -fsS "$WEB/login" | grep -q 'DocuMind'
curl -fsS -D - -o /dev/null "$WEB/login" | grep -qi '^content-security-policy:.*frame-ancestors'


echo "Smoke test passed."
