import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { qk } from '@/api/queryKeys'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { ChevronDownIcon, PlusIcon } from '@/components/ui/icons'
import { useDocuments } from '@/features/documents/queries'
import { useEnergyProfile, useLiveEnergy } from '@/features/energy/queries'
import { useHousehold } from '@/features/household/useHousehold'
import { availableSources, liveContextRows } from '@/features/suryaa/context'
import { Composer } from '@/features/suryaa/components/Composer'
import { ConversationList } from '@/features/suryaa/components/ConversationList'
import { PreferencesCard } from '@/features/suryaa/components/PreferencesCard'
import { Thread } from '@/features/suryaa/components/Thread'
import { useSystemKind } from '@/features/suryaa/hooks'
import { useIsDesktop, useMediaQuery } from '@/hooks/useMediaQuery'
import { newConversation, selectTurns } from '@/features/suryaa/suryaaSlice'
import { cn } from '@/lib/cn'

function SidePanel({ householdId }: { householdId: string | null }) {
  return (
    <div className="flex flex-col gap-[14px]">
      <ConversationList householdId={householdId} />
      <PreferencesCard />
    </div>
  )
}

function Context({ className }: { className?: string }) {
  const { data: live, isPending } = useLiveEnergy()
  const { data: documents } = useDocuments()
  const kind = useSystemKind()
  const rows = liveContextRows(live, kind)
  const sources = availableSources(kind, documents ? documents.length : null)
  return (
    <div className={cn('flex flex-col gap-[14px]', className)}>
      <Card title="Live context">
        {rows.length ? (
          <dl className="flex flex-col gap-2.5 text-[12px]">
            {rows.map(({ label, value, detail }) => (
              <div key={label} className="flex items-baseline justify-between gap-3">
                <dt className="shrink-0 text-mute">{label}</dt>
                <dd className="text-right">
                  <span className="font-mono whitespace-nowrap text-ink">{value}</span>
                  {detail && <span className="block text-[11px] whitespace-nowrap text-ink-2">{detail}</span>}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="text-[12px] text-mute">
            {isPending ? 'Reading your system…' : 'Live data is not available right now.'}
          </p>
        )}
      </Card>
      <Card title="Sources Suryaa can check">
        <ul className="flex flex-col gap-2 text-[12px] text-ink-2">
          {sources.map((s) => (
            <li key={s.label} className="flex items-baseline gap-2">
              <span
                aria-hidden
                className={cn(
                  'size-1.5 shrink-0 translate-y-[-1px] rounded-full',
                  s.available ? 'bg-success' : 'bg-mute/50',
                )}
              />
              <span className={cn(!s.available && 'text-mute')}>
                {s.label}
                {s.note && <span className="text-mute"> · {s.note}</span>}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}

/** A panel that is a sidebar on wide screens and a collapsible section below the chat on narrow ones. */
function Collapsible({ summary, children }: { summary: string; children: ReactNode }) {
  return (
    <details className="group rounded-[16px] border border-line">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 px-4 text-[13px] font-medium text-ink [&::-webkit-details-marker]:hidden">
        {summary}
        <ChevronDownIcon size={16} className="text-mute transition-transform group-open:rotate-180" />
      </summary>
      <div className="p-2 pt-0">{children}</div>
    </details>
  )
}

export default function SuryaaPage() {
  const dispatch = useAppDispatch()
  const queryClient = useQueryClient()
  const turns = useAppSelector(selectTurns)
  const activeHousehold = useHousehold()
  const { data: profile } = useEnergyProfile()
  const householdId = activeHousehold ?? profile?.household_id ?? null
  const [params, setParams] = useSearchParams()
  // A `?q=` link pre-fills the composer; the question is only sent when the user sends it.
  const [prefill] = useState(() => params.get('q')?.slice(0, 500) ?? '')
  const composer = useRef<HTMLInputElement>(null)
  const desktop = useIsDesktop()
  const wide = useMediaQuery('(min-width: 1536px)', true)
  const answered = turns.filter((t) => t.role === 'assistant' && t.status === 'done').length

  useEffect(() => {
    if (!params.has('q')) return
    setParams({}, { replace: true })
    composer.current?.focus()
  }, [params, setParams])

  // A new answer may have created or moved a stored conversation.
  useEffect(() => {
    if (answered > 0) void queryClient.invalidateQueries({ queryKey: qk.conversations })
  }, [answered, queryClient])

  const startNew = () => {
    dispatch(newConversation())
    composer.current?.focus()
  }

  return (
    <>
      <PageHeader
        title="Ask Suryaa"
        subtitle="Plain answers with real numbers from your own system."
        actions={
          <Button
            variant="subtle"
            size="sm"
            className="rounded-[10px] lg:hidden"
            icon={<PlusIcon size={14} />}
            onClick={startNew}
          >
            New conversation
          </Button>
        }
      />
      <div className="grid gap-[14px] lg:grid-cols-[240px_minmax(0,1fr)] 2xl:grid-cols-[240px_minmax(0,1fr)_260px]">
        {desktop && (
          <div className="flex flex-col gap-[14px]">
            <Button
              variant="subtle"
              size="sm"
              className="w-full rounded-[10px]"
              icon={<PlusIcon size={14} />}
              onClick={startNew}
            >
              New conversation
            </Button>
            <SidePanel householdId={householdId} />
          </div>
        )}
        <section className="app-card flex min-h-[min(620px,calc(100dvh-220px))] min-w-0 flex-col p-4 sm:p-5">
          <div className="flex-1">
            {turns.length ? (
              <Thread />
            ) : (
              <EmptyState
                icon={<SuryaaOrb size={40} />}
                title="What would you like to know?"
                body="Ask about your solar, battery, appliances or anything your inverter is telling you."
                className="py-16"
              />
            )}
          </div>
          <div className="mt-5 border-t border-line pt-4">
            <Composer inputRef={composer} initialText={prefill} />
          </div>
        </section>
        {wide ? (
          <Context />
        ) : (
          <div className="flex min-w-0 flex-col gap-[14px] lg:col-start-2">
            {!desktop && (
              <Collapsible summary="Conversations and preferences">
                <SidePanel householdId={householdId} />
              </Collapsible>
            )}
            <Collapsible summary="Live context and sources">
              <Context className="sm:grid sm:grid-cols-2" />
            </Collapsible>
          </div>
        )}
      </div>
    </>
  )
}
