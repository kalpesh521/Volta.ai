/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  /** Public MCP endpoint shown in Settings → AI apps (the backend's MCP_PUBLIC_URL). */
  readonly VITE_MCP_URL?: string
  /** "true" shows paid plan tiers (pricing page and link). Unset or anything else hides them. See src/lib/features.ts. */
  readonly VITE_PLAN_TIERS_ENABLED?: string
}
