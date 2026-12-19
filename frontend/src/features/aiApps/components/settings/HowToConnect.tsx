import { Card } from '@/components/app/Card'
import { AI_APPS_COPY } from '../../copy'
import { claudeCodeCommand } from '../../view'
import { CopyBlock } from '../CopyBlock'

/** Where to point an AI app. Without a known MCP address the steps say how to get one instead of guessing it. */
export function HowToConnect({ mcpUrl }: { mcpUrl: string | null }) {
  return (
    <Card title="How to connect">
      <div className="flex flex-col gap-4 text-[12px] text-ink-2">
        <ol className="flex list-decimal flex-col gap-1.5 pl-5">
          <li>In your AI app, add a custom connector (or MCP server) with Volta’s MCP address.</li>
          <li>Sign in to Volta when the app asks, pick one home and choose what it can do.</li>
          <li>Confirm any device switch it asks for on the Actions page. Disconnect it here at any time.</li>
        </ol>
        {mcpUrl ? (
          <>
            <CopyBlock label="MCP address" value={mcpUrl} />
            <CopyBlock label="Claude Code" value={claudeCodeCommand(mcpUrl)} />
          </>
        ) : (
          <p className="rounded-[10px] border border-line bg-surface-2/50 p-3">
            This Volta app doesn’t know its public MCP address. Ask whoever runs your Volta server for it, or
            create a developer token under Advanced: the address is shown with the token.
          </p>
        )}
        <p className="text-mute">{AI_APPS_COPY.settings.oauthNote}</p>
      </div>
    </Card>
  )
}
