/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  /** Public MCP endpoint shown in Settings → AI apps (the backend's MCP_PUBLIC_URL). */
  readonly VITE_MCP_URL?: string
}
