import { useMemo, useState } from 'react'
import { API_BASE } from '@/api/http'
import { ConnectedApps } from '@/features/aiApps/components/settings/ConnectedApps'
import { DeveloperTokens } from '@/features/aiApps/components/settings/DeveloperTokens'
import { HowToConnect } from '@/features/aiApps/components/settings/HowToConnect'
import { RecentActivity } from '@/features/aiApps/components/settings/RecentActivity'
import { useMcpInfo } from '@/features/aiApps/queries'
import { resolveMcpUrl } from '@/features/aiApps/view'
import { homeLabel } from '@/features/household/activeHome'
import { useHomesView } from '@/features/household/useHomesView'

/** Settings → AI apps: apps connected over MCP, what they did, how to connect one, and developer tokens. */
export default function AiAppsSettings() {
  const { homes, active, activeId } = useHomesView(false)
  // The backend knows its public MCP address; a developer token also carries it, and VITE_MCP_URL is a last resort.
  const { data: info } = useMcpInfo()
  const [tokenMcpUrl, setTokenMcpUrl] = useState<string | null>(null)
  const mcpUrl = resolveMcpUrl({
    fromServer: info?.mcp_url,
    fromToken: tokenMcpUrl,
    configured: import.meta.env.VITE_MCP_URL,
    apiBase: API_BASE,
  })
  const homeNames = useMemo(
    () => new Map(homes.map((home) => [home.household_id, homeLabel(home, homes)])),
    [homes],
  )

  return (
    <div className="flex flex-col gap-[14px]">
      <ConnectedApps />
      <RecentActivity homeNames={homeNames} />
      <HowToConnect mcpUrl={mcpUrl} />
      <DeveloperTokens
        householdId={activeId}
        homeLabel={active ? homeLabel(active, homes) : 'Your primary home'}
        onMinted={(token) => setTokenMcpUrl(token.mcp_url)}
      />
    </div>
  )
}
