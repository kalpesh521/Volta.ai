"""
OAuth 2.1 authorization server for Volta's MCP server: AI apps show "Sign in to Volta", the user approves ONE home and
the scopes on a consent page in the Volta app, and the app gets 15-minute access tokens with rotating refresh tokens.

The HTTP protocol (metadata, /authorize, /token, /register, /revoke, PKCE, client authentication) is the MCP SDK's
(`mcp.server.auth`); this package supplies Volta's provider and policy:

* `config`      the server's settings as one value (`OAuthConfig`).
* `scopes`      consent-page wording for each scope, default scopes.
* `credentials` random codes/tokens/ids, hashing, derived client secrets.
* `redirects`   which redirect URIs a client may register.
* `models`      clients, grants (connections) and refresh tokens (migration 2026121902).
* `repository`  database access for those tables.
* `state`       consent requests and authorization codes (memory or Redis, atomic single use).
* `grants`      issuing and revoking a grant's tokens (one path for "end this connection").
* `provider`    the SDK `OAuthAuthorizationServerProvider`.
* `consent`     approve / deny / connections for the signed-in user; `app_router` exposes it.
* `rate_limit`  per-IP limit for the SDK endpoints.
* `mount`       wiring into the FastAPI app; `deps` the shared instances; `maintenance` the cleanup sweep.
"""
