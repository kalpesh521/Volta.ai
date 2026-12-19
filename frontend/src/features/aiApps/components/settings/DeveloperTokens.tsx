import { useId, useState, type FormEvent } from 'react'
import { MCP_SCOPES, type DeveloperToken } from '@/api/endpoints/mcp'
import { errorMessage } from '@/api/errors'
import { Field, Input, Select } from '@/components/app/Field'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { AlertIcon, ChevronDownIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { AI_APPS_COPY } from '../../copy'
import { useCreateDeveloperToken, useRevokeDeveloperToken } from '../../queries'
import {
  claudeCodeTokenCommand,
  DEFAULT_TOKEN_LIFETIME,
  DEFAULT_TOKEN_SCOPES,
  formatDateTime,
  isSensitiveScope,
  scopeLabel,
  TOKEN_LIFETIMES,
  tokenRequest,
} from '../../view'
import { CopyBlock } from '../CopyBlock'
import { ScopeChips } from './ScopeChips'

function MintedToken({ token, onDone }: { token: DeveloperToken; onDone: () => void }) {
  return (
    <div className="flex flex-col gap-3 rounded-[12px] border border-solar/55 bg-solar/10 p-4">
      <p className="flex items-start gap-2 text-[12px] font-medium text-accent-ink" role="status">
        <AlertIcon size={14} className="mt-px shrink-0" aria-hidden />
        Copy this token now: it is shown only once. {AI_APPS_COPY.settings.tokenWarning}
      </p>
      <CopyBlock label="Access token" value={token.access_token} secret />
      <p className="text-[12px] text-ink-2">Expires {formatDateTime(token.expires_at)}</p>
      <ScopeChips scopes={token.scopes} />
      <CopyBlock
        label="Claude Code"
        value={claudeCodeTokenCommand(token.mcp_url, token.access_token)}
        secret
      />
      <Button size="xs" variant="subtle" className="self-start" onClick={onDone}>
        Done, hide the token
      </Button>
    </div>
  )
}

function TokenForm({
  homeLabel,
  householdId,
  onMinted,
}: {
  homeLabel: string
  householdId: string | null
  onMinted: (token: DeveloperToken) => void
}) {
  const create = useCreateDeveloperToken()
  const scopesId = useId()
  const [clientName, setClientName] = useState('')
  const [scopes, setScopes] = useState<readonly string[]>(DEFAULT_TOKEN_SCOPES)
  const [ttlMinutes, setTtlMinutes] = useState<number>(DEFAULT_TOKEN_LIFETIME)
  const [formError, setFormError] = useState<string | null>(null)

  if (create.data) return <MintedToken token={create.data} onDone={() => create.reset()} />

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (create.isPending) return
    const result = tokenRequest({ clientName, householdId, scopes, ttlMinutes })
    if (!result.ok) return setFormError(result.error)
    setFormError(null)
    create.mutate(result.body, { onSuccess: onMinted })
  }

  const error =
    formError ?? (create.isError ? errorMessage(create.error, 'We couldn’t create a token.') : null)

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" hint="The app or script that will use it.">
          {(id, describedBy) => (
            <Input
              id={id}
              aria-describedby={describedBy}
              maxLength={64}
              autoComplete="off"
              placeholder="e.g. my-laptop-claude-code"
              value={clientName}
              onChange={(event) => setClientName(event.target.value)}
            />
          )}
        </Field>
        <Field label="Lifetime">
          {(id) => (
            <Select
              id={id}
              value={ttlMinutes}
              onChange={(event) => setTtlMinutes(Number(event.target.value))}
            >
              {TOKEN_LIFETIMES.map((option) => (
                <option key={option.minutes} value={option.minutes}>
                  {option.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <p className="text-[12px] text-ink-2">
        Home: <span className="font-semibold text-ink">{homeLabel}</span> (the home you’re viewing)
      </p>
      <fieldset className="flex flex-col gap-2" aria-describedby={`${scopesId}-note`}>
        <legend className="mb-1 text-[11px] tracking-[0.04em] text-ink-2 uppercase">Permissions</legend>
        {MCP_SCOPES.map((scope) => (
          <label
            key={scope}
            className="flex min-h-9 cursor-pointer items-center gap-2.5 text-[13px] text-ink"
          >
            <input
              type="checkbox"
              className="size-4 accent-volta"
              checked={scopes.includes(scope)}
              onChange={(event) =>
                setScopes((current) =>
                  event.target.checked ? [...current, scope] : current.filter((s) => s !== scope),
                )
              }
            />
            <span className={cn(isSensitiveScope(scope) && 'text-accent-ink')}>{scopeLabel(scope)}</span>
          </label>
        ))}
        <p id={`${scopesId}-note`} className="text-[11px] text-mute">
          {AI_APPS_COPY.consent.sensitiveNote}
        </p>
      </fieldset>
      {error && (
        <p role="alert" className="text-[12px] text-danger-ink">
          {error}
        </p>
      )}
      <Button
        type="submit"
        size="sm"
        className="self-start"
        disabled={create.isPending}
        icon={create.isPending ? <Spinner className="size-3" /> : undefined}
      >
        Create token
      </Button>
    </form>
  )
}

function RevokeTokenForm() {
  const revoke = useRevokeDeveloperToken()
  const [token, setToken] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const value = token.trim()
    if (!value || revoke.isPending) return
    revoke.mutate(value, { onSuccess: () => setToken('') })
  }

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-3">
      <Field label="Revoke a token" hint="Paste a token you created. Apps using it lose access immediately.">
        {(id, describedBy) => (
          <Input
            id={id}
            aria-describedby={describedBy}
            autoComplete="off"
            spellCheck={false}
            className="font-mono text-[12px]"
            value={token}
            onChange={(event) => {
              setToken(event.target.value)
              if (!revoke.isIdle) revoke.reset()
            }}
          />
        )}
      </Field>
      {revoke.isSuccess && (
        <p role="status" className="text-[12px] text-success-ink">
          Token revoked.
        </p>
      )}
      {revoke.isError && (
        <p role="alert" className="text-[12px] text-danger-ink">
          {errorMessage(revoke.error, 'We couldn’t revoke that token.')}
        </p>
      )}
      <Button
        type="submit"
        size="sm"
        variant="danger"
        className="self-start"
        disabled={!token.trim() || revoke.isPending}
        icon={revoke.isPending ? <Spinner className="size-3" /> : undefined}
      >
        Revoke
      </Button>
    </form>
  )
}

/** Hand-made tokens for scripts and apps without sign-in support; collapsed because most people never need them. */
export function DeveloperTokens(props: {
  homeLabel: string
  householdId: string | null
  onMinted: (token: DeveloperToken) => void
}) {
  return (
    <details className="group app-card">
      <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-3 px-[18px] text-[13px] font-semibold text-ink [&::-webkit-details-marker]:hidden">
        Advanced: developer tokens
        <ChevronDownIcon
          size={16}
          className="text-mute transition-transform group-open:rotate-180"
          aria-hidden
        />
      </summary>
      <div className="flex flex-col gap-6 px-[18px] pb-[18px]">
        <p className="text-[12px] text-ink-2">
          For apps that can’t sign in, create a token for one home and pass it as a header.{' '}
          {AI_APPS_COPY.settings.tokenWarning}
        </p>
        <TokenForm {...props} />
        <div className="border-t border-line pt-5">
          <RevokeTokenForm />
        </div>
      </div>
    </details>
  )
}
