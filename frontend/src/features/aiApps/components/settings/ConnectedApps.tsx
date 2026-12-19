import { useState } from 'react'
import type { McpConnection } from '@/api/endpoints/mcp'
import { errorMessage } from '@/api/errors'
import { Card } from '@/components/app/Card'
import { ConfirmDialog } from '@/components/app/ConfirmDialog'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { SparkleIcon } from '@/components/ui/icons'
import { AI_APPS_COPY } from '../../copy'
import { useDisconnectApp, useMcpConnections } from '../../queries'
import { formatDate, lastUsedLabel } from '../../view'
import { ScopeChips } from './ScopeChips'

function ConnectionRow({
  connection,
  onDisconnect,
}: {
  connection: McpConnection
  onDisconnect: () => void
}) {
  return (
    <li className="flex flex-col gap-3 py-3.5 sm:flex-row sm:items-start sm:justify-between">
      <div className="flex min-w-0 flex-col gap-2">
        <p className="text-[13px] text-ink">
          <span className="font-semibold break-words">{connection.client_name}</span>
          <span className="text-ink-2"> · {connection.home_label}</span>
        </p>
        <ScopeChips scopes={connection.scopes} />
        <p className="text-[11px] text-mute">
          Connected {formatDate(connection.created_at)} · Last used {lastUsedLabel(connection.last_used_at)}
        </p>
      </div>
      <Button
        size="xs"
        variant="danger"
        className="shrink-0 self-start"
        aria-label={`Disconnect ${connection.client_name}`}
        onClick={onDisconnect}
      >
        Disconnect
      </Button>
    </li>
  )
}

/** Apps the user approved on the consent page, each limited to one home; disconnecting revokes the grant. */
export function ConnectedApps() {
  const connections = useMcpConnections()
  const disconnect = useDisconnectApp()
  const [target, setTarget] = useState<McpConnection | null>(null)

  const close = () => {
    if (disconnect.isPending) return
    disconnect.reset()
    setTarget(null)
  }

  return (
    <Card title="Connected apps">
      {connections.isPending ? (
        <div className="flex flex-col gap-2" aria-label="Loading connected apps" role="status">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : connections.isError ? (
        <ErrorState
          message={errorMessage(connections.error, 'We couldn’t load your connected apps.')}
          onRetry={() => void connections.refetch()}
        />
      ) : !connections.data.length ? (
        <EmptyState
          icon={<SparkleIcon />}
          title="No AI apps connected"
          body="Connect claude.ai, ChatGPT, Claude Code or another app using the steps below."
        />
      ) : (
        <ul className="-my-3.5 divide-y divide-line">
          {connections.data.map((connection) => (
            <ConnectionRow
              key={connection.grant_id}
              connection={connection}
              onDisconnect={() => setTarget(connection)}
            />
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={!!target}
        title={target ? `Disconnect ${target.client_name}?` : 'Disconnect'}
        confirmLabel="Disconnect"
        danger
        pending={disconnect.isPending}
        error={
          disconnect.isError
            ? errorMessage(disconnect.error, 'We couldn’t disconnect it. Please try again.')
            : null
        }
        onCancel={close}
        onConfirm={() => target && disconnect.mutate(target.grant_id, { onSuccess: () => setTarget(null) })}
      >
        <p>
          {target?.client_name} will no longer be able to read {target?.home_label}’s data or ask to switch
          its devices. {AI_APPS_COPY.settings.disconnectedNote} You can connect it again from the app at any
          time.
        </p>
      </ConfirmDialog>
    </Card>
  )
}
