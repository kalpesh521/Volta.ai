import { useState, type FormEvent } from 'react'
import type {
  ConnectionTestResult,
  ConnectorCapabilities,
  ConnectorProvider,
  SolarConnection,
} from '@/api/endpoints/connectors'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { ConfirmDialog } from '@/components/app/ConfirmDialog'
import { Field, Input, PasswordInput } from '@/components/app/Field'
import { ProviderPicker } from '@/features/connection/ProviderPicker'
import { ErrorState, Skeleton, Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { AlertIcon, CheckIcon, CloseIcon } from '@/components/ui/icons'
import { CopyBlock } from '@/features/aiApps/components/CopyBlock'
import {
  useConnectionMutations,
  useConnectorProviders,
  useSolarConnection,
} from '@/features/connection/queries'
import {
  CAPABILITY_NOTE,
  STATUS_VIEW,
  capabilityRows,
  connectionRequest,
  isDemoConnection,
  needsReconnect,
  providerForBrand,
  testSuccessText,
  updatedAgo,
} from '@/features/connection/view'
import { ESTIMATED_TEXT } from '@/features/energy/estimated'
import { NOT_REPORTED } from '@/features/energy/reported'
import { formatKw } from '@/features/energy/systemView'
import { useOnboardingSummary } from '@/features/onboarding/queries'
import { useNow } from '@/hooks/useNow'
import { formatDay, formatTime } from '@/lib/dates'

/**
 * Settings → Solar system connection: connect the home's real inverter instead of demo data.
 * Pick a provider → enter its credentials → test → save. Credentials live only in this component's state and the
 * request body: never in a URL, the query cache, logs or browser storage, and the form is cleared after a save.
 */
export default function ConnectionSettings() {
  const connection = useSolarConnection()
  const [editing, setEditing] = useState(false)
  // A webhook's push URL embeds a secret: shown once, from the save response, kept in memory only.
  const [webhookUrl, setWebhookUrl] = useState<string | null>(null)

  if (connection.isPending) return <Skeleton className="h-64 w-full" />
  if (connection.isError)
    return (
      <Card title="Solar system connection">
        <ErrorState message={errorMessage(connection.error)} onRetry={() => void connection.refetch()} />
      </Card>
    )

  const demo = isDemoConnection(connection.data)
  const showForm = demo || editing || needsReconnect(connection.data.status)

  return (
    <div className="flex flex-col gap-[14px]">
      {webhookUrl && <WebhookUrlOnce url={webhookUrl} onDone={() => setWebhookUrl(null)} />}
      {demo ? (
        <DemoNotice />
      ) : (
        <CurrentConnection connection={connection.data} onChange={() => setEditing(true)} />
      )}
      {showForm && (
        <ConnectForm
          reconnecting={!demo}
          currentProvider={demo ? null : connection.data.provider}
          onCancel={!demo && editing ? () => setEditing(false) : undefined}
          onSaved={(url) => {
            setEditing(false)
            setWebhookUrl(url ?? null)
          }}
        />
      )}
    </div>
  )
}

function DemoNotice() {
  return (
    <Card title="Solar system connection" action={<Badge tone="yellow">Demo data</Badge>}>
      <p className="text-[13px] text-ink-2">
        Your dashboard is showing demo data from Volta’s simulator. Connect your inverter below to see your
        real solar, home use, grid and battery figures.
      </p>
      <p className="mt-2 text-[12px] text-mute">
        Some inverters don’t report every value (often the battery level or health). Volta marks those as “not
        reported” rather than guessing.
      </p>
    </Card>
  )
}

function CurrentConnection({ connection, onChange }: { connection: SolarConnection; onChange: () => void }) {
  const now = useNow(30_000)
  const disconnect = useConnectionMutations().disconnect
  const [confirming, setConfirming] = useState(false)
  const status = STATUS_VIEW[connection.status] ?? { tone: 'neutral', label: connection.status }
  const ago = updatedAgo(connection.last_success_at, now)
  const reconnect = needsReconnect(connection.status)

  return (
    <Card
      title="Solar system connection"
      action={
        <Badge tone={status.tone} dot={connection.status === 'active'}>
          {status.label}
        </Badge>
      }
    >
      <dl className="flex flex-col divide-y divide-line text-[12px]">
        <InfoRow label="Inverter" value={connection.label} />
        <InfoRow
          label="Last update"
          value={
            connection.last_success_at
              ? `${formatDay(connection.last_success_at)} ${formatTime(connection.last_success_at)}${ago ? ` · ${ago}` : ''}`
              : 'No data received yet'
          }
        />
        {connection.poll_interval_s !== null && (
          <InfoRow label="Checks every" value={`${Math.round(connection.poll_interval_s / 60) || 1} min`} />
        )}
        {connection.last_error && <InfoRow label="Last error" value={connection.last_error} danger />}
      </dl>
      {connection.capabilities && (
        <div className="mt-4">
          <p className="mb-2 text-[11px] tracking-[0.04em] text-ink-2 uppercase">
            What your inverter reports
          </p>
          <CapabilityList capabilities={connection.capabilities} />
        </div>
      )}
      {reconnect && (
        <p
          role="alert"
          className="mt-4 flex items-start gap-2 rounded-lg bg-danger/10 px-3 py-2 text-[12px] text-danger-ink"
        >
          <AlertIcon size={14} className="mt-px shrink-0" aria-hidden />
          {connection.status === 'auth_failed'
            ? 'Your inverter rejected the saved credentials. Enter them again below to reconnect.'
            : 'Volta can’t read from your inverter right now. Test and save the connection again below to reconnect.'}
        </p>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        {!reconnect && (
          <Button size="xs" variant="subtle" onClick={onChange}>
            Change connection
          </Button>
        )}
        <Button size="xs" variant="danger" onClick={() => setConfirming(true)}>
          Disconnect
        </Button>
      </div>
      <ConfirmDialog
        open={confirming}
        title="Disconnect your inverter?"
        confirmLabel="Disconnect"
        danger
        pending={disconnect.isPending}
        error={
          disconnect.isError
            ? errorMessage(disconnect.error, 'We couldn’t disconnect. Please try again.')
            : null
        }
        onCancel={() => {
          disconnect.reset()
          setConfirming(false)
        }}
        onConfirm={() =>
          disconnect.mutate(undefined, {
            onSuccess: () => {
              disconnect.reset()
              setConfirming(false)
            },
          })
        }
      >
        Volta stops reading from {connection.label} and deletes the saved credentials. Your dashboard goes
        back to demo data. Readings already received are kept.
      </ConfirmDialog>
    </Card>
  )
}

function InfoRow({ label, value, danger }: { label: string; value: string; danger?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-2">
      <dt className="shrink-0 text-mute">{label}</dt>
      <dd className={danger ? 'text-right break-words text-danger-ink' : 'text-right text-ink'}>{value}</dd>
    </div>
  )
}

function CapabilityList({ capabilities }: { capabilities: ConnectorCapabilities }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-[12px]" aria-label="What your inverter reports">
      {capabilityRows(capabilities).map((row) => (
        <li key={row.key} className="flex items-center gap-1.5">
          {row.status === 'reported' ? (
            <CheckIcon size={13} className="text-success-ink" aria-hidden />
          ) : row.status === 'estimated' ? (
            <span aria-hidden className="w-[13px] text-center text-[13px] leading-none text-ink-2">
              ≈
            </span>
          ) : (
            <CloseIcon size={13} className="text-mute" aria-hidden />
          )}
          <span
            className={
              row.status === 'reported' ? 'text-ink' : row.status === 'estimated' ? 'text-ink-2' : 'text-mute'
            }
            title={row.status === 'estimated' ? ESTIMATED_TEXT : undefined}
          >
            {row.label}
            {row.status !== 'reported' && `: ${CAPABILITY_NOTE[row.status]}`}
          </span>
          <span className="sr-only">{row.reported ? ': reported' : ''}</span>
        </li>
      ))}
    </ul>
  )
}

function WebhookUrlOnce({ url, onDone }: { url: string; onDone: () => void }) {
  return (
    <div className="flex flex-col gap-3 rounded-[12px] border border-solar/55 bg-solar/10 p-4">
      <p className="flex items-start gap-2 text-[12px] font-medium text-accent-ink" role="status">
        <AlertIcon size={14} className="mt-px shrink-0" aria-hidden />
        Copy this webhook address now: you won’t see it again. It contains a secret, so only paste it into
        your inverter or data logger.
      </p>
      <CopyBlock label="Webhook URL" value={url} secret />
      <Button size="xs" variant="subtle" className="self-start" onClick={onDone}>
        Done, hide the address
      </Button>
    </div>
  )
}

function ConnectForm({
  reconnecting,
  currentProvider,
  onCancel,
  onSaved,
}: {
  reconnecting: boolean
  currentProvider: string | null
  onCancel?: () => void
  onSaved: (webhookUrl: string | undefined) => void
}) {
  const providers = useConnectorProviders()
  const summary = useOnboardingSummary()
  const { test, save } = useConnectionMutations()
  const [chosen, setChosen] = useState<string | null>(null)
  const [values, setValues] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)

  if (providers.isPending) return <Skeleton className="h-48 w-full" />
  if (providers.isError)
    return (
      <Card title="Connect your inverter">
        <ErrorState message={errorMessage(providers.error)} onRetry={() => void providers.refetch()} />
      </Card>
    )

  const list = providers.data.providers
  // The current provider when reconnecting, else the brand picked in onboarding, else the first available one.
  const suggested =
    list.find((p) => p.provider === currentProvider) ??
    providerForBrand(summary.data?.system.inverter_brand, list) ??
    list.find((p) => p.available) ??
    null
  const provider = list.find((p) => p.provider === chosen) ?? suggested

  const resetResults = () => {
    test.reset()
    save.reset()
    setFormError(null)
  }

  const pick = (id: string) => {
    setChosen(id)
    setValues({})
    resetResults()
  }

  const build = () => {
    if (!provider?.available) return null
    const result = connectionRequest(provider, values)
    if (!result.ok) {
      setFormError(`Fill in: ${result.missing.join(', ')}.`)
      return null
    }
    setFormError(null)
    return result.body
  }

  const runTest = () => {
    const body = build()
    if (body) test.mutate(body)
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const body = build()
    if (!body || save.isPending) return
    // mutateAsync, not mutate's callbacks: a successful save swaps this form out (the connection becomes active),
    // and per-call callbacks of an unmounted observer never run, which would lose the one-time webhook URL.
    save
      .mutateAsync(body)
      .then((saved) => {
        // Clear every trace of the credentials: the form, and both mutations' stored variables.
        setValues({})
        test.reset()
        save.reset()
        onSaved(saved.webhook_url)
      })
      .catch(() => undefined) // shown from save.error
  }

  const busy = test.isPending || save.isPending
  const tested = test.data
  const error =
    formError ?? (save.isError ? errorMessage(save.error, 'We couldn’t connect your inverter.') : null)

  return (
    <Card
      title={reconnecting ? 'Reconnect your inverter' : 'Connect your inverter'}
      action={
        onCancel && (
          <Button size="xs" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )
      }
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4" autoComplete="off">
        <div>
          <ProviderPicker providers={list} value={provider?.provider ?? null} onChange={pick} />
          {provider?.available && provider.note && (
            <p className="mt-2.5 text-[12px] text-mute">{provider.note}</p>
          )}
        </div>

        {provider && !provider.available && (
          <p className="rounded-lg bg-surface-2/60 px-3 py-2 text-[12px] text-ink-2">
            {provider.note ?? `${provider.label} can’t be connected yet.`} Volta keeps showing demo data for
            now.
          </p>
        )}

        {provider?.available && (
          <>
            {provider.fields.length > 0 && (
              <div className="grid gap-4 sm:grid-cols-2">
                {provider.fields.map((field) => (
                  <CredentialField
                    key={`${provider.provider}:${field.name}`}
                    field={field}
                    value={values[field.name] ?? ''}
                    onChange={(value) => {
                      setValues((prev) => ({ ...prev, [field.name]: value }))
                      if (test.data || test.isError) test.reset()
                    }}
                  />
                ))}
              </div>
            )}
            {tested && <TestResult result={tested} provider={provider.provider} />}
            {test.isError && (
              <p role="alert" className="text-[12px] text-danger-ink">
                {errorMessage(test.error, 'We couldn’t test the connection.')}
              </p>
            )}
            {error && (
              <p role="alert" className="text-[12px] text-danger-ink">
                {error}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="subtle"
                disabled={busy}
                onClick={runTest}
                icon={test.isPending ? <Spinner /> : undefined}
              >
                Test connection
              </Button>
              <Button
                type="submit"
                size="sm"
                className="rounded-[10px]"
                disabled={busy || !tested?.ok}
                icon={save.isPending ? <Spinner /> : undefined}
              >
                Save &amp; connect
              </Button>
            </div>
            {!tested?.ok && (
              <p className="text-[11px] text-mute">Test the connection first; then you can save it.</p>
            )}
          </>
        )}
      </form>
    </Card>
  )
}

function CredentialField({
  field,
  value,
  onChange,
}: {
  field: ConnectorProvider['fields'][number]
  value: string
  onChange: (value: string) => void
}) {
  return (
    <Field
      label={field.required === false ? `${field.label} (optional)` : field.label}
      hint={field.help ?? undefined}
    >
      {(id, describedBy) =>
        field.secret ? (
          <PasswordInput
            id={id}
            aria-describedby={describedBy}
            value={value}
            autoComplete="new-password"
            spellCheck={false}
            onChange={(e) => onChange(e.target.value)}
          />
        ) : (
          <Input
            id={id}
            aria-describedby={describedBy}
            value={value}
            autoComplete="off"
            spellCheck={false}
            onChange={(e) => onChange(e.target.value)}
          />
        )
      }
    </Field>
  )
}

function TestResult({ result, provider }: { result: ConnectionTestResult; provider: string }) {
  if (!result.ok)
    return (
      <div
        role="alert"
        className="rounded-[12px] border border-danger/40 bg-danger/10 p-3 text-[12px] text-danger-ink"
      >
        <p className="font-medium">Connection failed</p>
        <p className="mt-1">
          {result.error ?? 'Your inverter didn’t accept these details. Check them and try again.'}
        </p>
      </div>
    )
  const sample = result.sample
  return (
    <div
      role="status"
      className="flex flex-col gap-3 rounded-[12px] border border-success/35 bg-success/10 p-3"
    >
      <p className="flex items-center gap-2 text-[12px] font-medium text-success-ink">
        <CheckIcon size={13} aria-hidden /> {testSuccessText(provider, result.capabilities)}
      </p>
      {result.capabilities && <CapabilityList capabilities={result.capabilities} />}
      {sample && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-[12px] sm:grid-cols-3">
          <SampleItem label="Solar" value={formatKw(sample.solar_power_kw)} />
          <SampleItem label="Home use" value={formatKw(sample.home_load_power_kw)} />
          <SampleItem label="From grid" value={formatKw(sample.grid_import_power_kw)} />
          <SampleItem label="To grid" value={formatKw(sample.grid_export_power_kw)} />
          <SampleItem
            label="Battery level"
            value={sample.battery_soc_percent === null ? '—' : `${Math.round(sample.battery_soc_percent)}%`}
            title={sample.battery_soc_percent === null ? NOT_REPORTED : undefined}
          />
        </dl>
      )}
    </div>
  )
}

function SampleItem({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-[10px] tracking-[0.06em] text-mute uppercase">{label}</dt>
      <dd className="font-mono text-ink" title={title}>
        {value}
        {title && <span className="sr-only"> ({title})</span>}
      </dd>
    </div>
  )
}
