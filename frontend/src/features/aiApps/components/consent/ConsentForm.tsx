import { useMemo, useState } from 'react'
import type { ConsentRequest } from '@/api/endpoints/mcp'
import { errorMessage } from '@/api/errors'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { useNow } from '@/hooks/useNow'
import { AI_APPS_COPY } from '../../copy'
import { useConsentDecision, type ConsentChoice } from '../../queries'
import {
  acceptRedirect,
  canApprove,
  consentProblem,
  defaultHomeId,
  initialScopeSelection,
  msUntil,
  toggleScope,
  visibleScopes,
} from '../../view'
import { ConsentHeader } from './ConsentHeader'
import { ExpiryNotice } from './ExpiryNotice'
import { HomePicker } from './HomePicker'
import { ScopeList } from './ScopeList'

const t = AI_APPS_COPY.consent

/** Leave Volta for the AI app's redirect URI (https, loopback or a custom scheme); never routed in-app. */
const leaveTo = (url: string) => window.location.assign(url)

function decisionError(error: unknown): string {
  const problem = consentProblem(error)
  if (problem === 'expired') return t.expired
  if (problem === 'answered') return t.answered
  return errorMessage(error, t.unknown)
}

export function ConsentForm({ request }: { request: ConsentRequest }) {
  const scopes = useMemo(() => visibleScopes(request), [request])
  const order = useMemo(() => scopes.map((scope) => scope.scope), [scopes])
  const [householdId, setHouseholdId] = useState(() => defaultHomeId(request.homes))
  const [selected, setSelected] = useState(() => initialScopeSelection(request))
  const [redirectError, setRedirectError] = useState<string | null>(null)
  const [leaving, setLeaving] = useState(false)
  const decision = useConsentDecision(request.request_id)

  const remaining = msUntil(request.expires_at, useNow(1000, !leaving))
  const timedOut = remaining === 0
  const busy = decision.isPending || leaving
  const locked = busy || timedOut

  const decide = (choice: ConsentChoice) => {
    if (busy) return
    setRedirectError(null)
    decision.mutate(choice, {
      onSuccess: ({ redirect_to }) => {
        const target = acceptRedirect(redirect_to)
        if (!target) return setRedirectError(t.badRedirect)
        setLeaving(true)
        leaveTo(target)
      },
    })
  }

  const approve = () =>
    householdId && decide({ kind: 'approve', body: { household_id: householdId, scopes: selected } })

  const error = redirectError ?? (decision.isError ? decisionError(decision.error) : null)
  const pendingChoice = decision.variables?.kind

  return (
    <form
      className="flex flex-col gap-6"
      aria-busy={busy}
      onSubmit={(event) => {
        event.preventDefault()
        approve()
      }}
    >
      <ConsentHeader client={request.client} />
      <HomePicker homes={request.homes} value={householdId} onChange={setHouseholdId} disabled={locked} />
      <ScopeList
        scopes={scopes}
        selected={selected}
        disabled={locked}
        onToggle={(scope, on) => setSelected((current) => toggleScope(current, scope, on, order))}
      />
      <div className="flex flex-col gap-3 border-t border-line pt-5">
        <ExpiryNotice remainingMs={remaining} />
        {error && (
          <p role="alert" className="text-[12px] text-danger-ink">
            {error}
          </p>
        )}
        {leaving && (
          <p role="status" className="text-[12px] text-ink-2">
            {t.leaving}
          </p>
        )}
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button
            variant="subtle"
            size="md"
            className="w-full sm:w-auto"
            disabled={locked}
            icon={busy && pendingChoice === 'deny' ? <Spinner className="size-3.5" /> : undefined}
            onClick={() => decide({ kind: 'deny' })}
          >
            {t.deny}
          </Button>
          <Button
            type="submit"
            size="md"
            className="w-full sm:w-auto sm:min-w-[140px]"
            disabled={timedOut || !canApprove(householdId, selected, busy)}
            icon={busy && pendingChoice === 'approve' ? <Spinner className="size-3.5" /> : undefined}
          >
            {t.allow}
          </Button>
        </div>
      </div>
    </form>
  )
}
