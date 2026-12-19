"""
Volta's MCP server: external AI agents read one home's data and may *propose* a device action, behind a provenance gate.

Layout (each module is importable and testable on its own):

* `contracts`  typed values and ports shared by every module below (no I/O).
* `auth`       MCP access tokens: minting, verification, revocation, the `Principal` behind a request.
* `router`     `POST /integrations/mcp/tokens` and `.../revoke`: a signed-in user issues a token for one client;
               `GET /integrations/mcp/activity`: the user's recent tool calls.
* `ledger`     what untrusted text each MCP conversation was given (memory or Redis), and the per-client rate limit.
* `gate`       the provenance gate: pure rules that decide allow / warn / block for an action request.
* `quarantine` withholds a document chunk the gate caught telling an AI what to do.
* `audit`      one `mcp_tool_calls` row per tool call (`audit_models`): outcomes, the writer, the activity query, retention.
* `lifecycle`  the single wrapper around every tool call: timing, span, metric, structured log line and audit row.
* `tools`      the MCP tools, written against ports so they run without a database in tests.
* `server`     builds the `MCPServer`, the ASGI app mounted at `/mcp`, and its lifespan.

Design notes and known limits: docs/multi-agent/23-mcp-server.md.
"""
