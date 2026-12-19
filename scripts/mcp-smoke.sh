#!/usr/bin/env bash
# Smoke-test Volta's MCP server with plain curl: log in, mint an MCP token, list the tools, read the battery, propose an
# action, check that a request without a token is refused, then revoke the token.
#
#   EMAIL=you@example.com PASSWORD='...' ./scripts/mcp-smoke.sh            # API on http://localhost:8000
#   BASE=http://localhost:8011 EMAIL=... PASSWORD=... ./scripts/mcp-smoke.sh
#
# Needs: MCP_ENABLED=true on the API, an account that finished onboarding, python3 (for JSON; jq is not required).
# The proposal it creates waits for YOUR confirmation in the app and expires after ACTION_CONFIRMATION_TTL_SECONDS.
set -euo pipefail

BASE=${BASE:-http://localhost:8000}
: "${EMAIL:?set EMAIL to a Volta account that finished onboarding}"
: "${PASSWORD:?set PASSWORD}"
REQUEST=${REQUEST:-turn on the water heater}

json() { python3 -c "import sys, json; d = json.load(sys.stdin); print($1)"; }

LOGIN=$(curl -sf "$BASE/auth/login" -H 'Content-Type: application/json' \
  -d "$(python3 -c 'import json, sys; print(json.dumps({"email": sys.argv[1], "password": sys.argv[2]}))' "$EMAIL" "$PASSWORD")" \
  | json "d['access_token']")
echo "1. logged in"

MINTED=$(curl -sf "$BASE/integrations/mcp/tokens" -H "Authorization: Bearer $LOGIN" -H 'Content-Type: application/json' \
  -d '{"client_name":"mcp-smoke","scopes":["energy:read","knowledge:read","actions:propose"],"ttl_minutes":15}')
MCP=$(echo "$MINTED" | json "d['access_token']")
echo "2. MCP token minted: $(echo "$MINTED" | json "'home=' + d['household_id'] + ' scopes=' + ','.join(d['scopes']) + ' expires=' + d['expires_at']")"

# Protocol 2026-07-28 is stateless: every request carries its protocol version and client capabilities in params._meta.
META='"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}'
mcp() { curl -s "$BASE/mcp" -H "Authorization: Bearer $MCP" -H 'Content-Type: application/json' \
          -H 'Accept: application/json, text/event-stream' -d "$1"; }
tool_result() { json "json.loads(d['result']['content'][0]['text']) if 'result' in d else d"; }

echo "3. tools/list:"
mcp "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\",\"params\":{$META}}" \
  | json "'   ' + ', '.join(t['name'] for t in d['result']['tools']) if 'result' in d else d"

echo "4. get_battery_status:"
mcp "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/call\",\"params\":{\"name\":\"get_battery_status\",\"arguments\":{},$META}}" \
  | tool_result | sed 's/^/   /'

echo "5. propose_device_action(\"$REQUEST\"):"
mcp "{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":\"tools/call\",\"params\":{\"name\":\"propose_device_action\",\"arguments\":{\"request\":\"$REQUEST\",\"context_id\":\"smoke-1\"},$META}}" \
  | tool_result | sed 's/^/   /'
echo "   -> confirm or reject it in the Volta app (an MCP token cannot confirm)"

echo "6. request without a token: HTTP $(curl -s -o /dev/null -w '%{http_code}' "$BASE/mcp" -H 'Content-Type: application/json' -d '{}') (expect 401)"

curl -sf -o /dev/null "$BASE/integrations/mcp/tokens/revoke" -H "Authorization: Bearer $LOGIN" -H 'Content-Type: application/json' \
  -d "{\"token\":\"$MCP\"}"
echo "7. token revoked: tools/list now gives HTTP $(curl -s -o /dev/null -w '%{http_code}' "$BASE/mcp" -H "Authorization: Bearer $MCP" \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":4,\"method\":\"tools/list\",\"params\":{$META}}") (expect 401)"
