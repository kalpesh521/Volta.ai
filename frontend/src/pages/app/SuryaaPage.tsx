import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router'
import { assistantApi } from '@/api/endpoints/assistant'
import { ApiError } from '@/api/errors'
import { qk } from '@/api/queryKeys'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { PlusIcon } from '@/components/ui/icons'
import { useLiveEnergy } from '@/features/energy/queries'
import { useMemory } from '@/features/settings/queries'
import { Composer } from '@/features/suryaa/components/Composer'
import { Thread } from '@/features/suryaa/components/Thread'
import {
  askSuryaa,
  conversationLoaded,
  conversationStarted,
  selectConversationId,
  selectTurns,
  type ChatTurn,
} from '@/features/suryaa/suryaaSlice'
import { formatDay } from '@/lib/dates'
import { formatNumber } from '@/lib/format'
import { cn } from '@/lib/cn'

function History() {
  const dispatch = useAppDispatch()
  const active = useAppSelector(selectConversationId)
  const { data, error } = useQuery({
    queryKey: qk.conversations,
    queryFn: assistantApi.conversations,
    retry: false,
  })
  const { data: memory } = useMemory()
  const disabled = error instanceof ApiError && error.code === 'history_disabled'

  const open = async (id: string) => {
    const { messages } = await assistantApi.messages(id)
    const turns: ChatTurn[] = messages.map((m) =>
      m.role === 'user'
        ? { id: m.id, role: 'user', text: m.content, at: m.created_at }
        : m.answer
          ? {
              id: m.id,
              role: 'assistant',
              status: 'done',
              stages: [],
              at: m.created_at,
              response: {
                household_id: '',
                question: '',
                conversation_id: id,
                answer: m.answer,
                confidence: m.confidence ?? 'medium',
                warnings: [],
                tools_used: [],
                data_freshness: null,
                sources: [],
                route: 'single',
                proposal: null,
              },
            }
          : { id: m.id, role: 'assistant', status: 'error', stages: [], at: m.created_at, error: m.content },
    )
    dispatch(conversationLoaded({ id, turns }))
  }

  return (
    <div className="flex flex-col gap-[14px]">
      <Button
        variant="subtle"
        size="sm"
        className="w-full rounded-[10px]"
        icon={<PlusIcon size={14} />}
        onClick={() => dispatch(conversationStarted())}
      >
        New conversation
      </Button>
      <Card title="Conversations">
        {disabled ? (
          <p className="text-[11px] text-mute">
            Chat history is off for this workspace. Conversations last for this session only.
          </p>
        ) : !data?.conversations.length ? (
          <p className="text-[11px] text-mute">Your conversations will appear here.</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {data.conversations.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => void open(c.id)}
                  className={cn(
                    'w-full rounded-[10px] px-3 py-2.5 text-left',
                    active === c.id ? 'bg-volta/12 text-ink' : 'text-ink-2 hover:bg-surface-2',
                  )}
                >
                  <span className="block truncate text-[12px]">{c.title}</span>
                  <span className="text-[10px] text-mute">{formatDay(c.last_active_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Your preferences">
        {memory?.items.length ? (
          <ul className="flex flex-col gap-2 text-[11px] text-ink-2">
            {memory.items.slice(0, 4).map((item) => (
              <li key={item.id}>“{item.text}”</li>
            ))}
          </ul>
        ) : (
          <p className="text-[11px] text-mute">
            Suryaa remembers preferences you share, like “I prefer laundry before 10 am”.
          </p>
        )}
      </Card>
    </div>
  )
}

function Context() {
  const { data: live } = useLiveEnergy()
  const rows = live
    ? [
        ['Solar', `${formatNumber(live.solar.power_kw, 2)} kW`],
        ['Battery', `${Math.round(live.battery.soc_percent)}%`],
        ['Home load', `${formatNumber(live.load.power_kw, 2)} kW`],
        ['Grid', live.grid.status],
      ]
    : []
  return (
    <div className="flex flex-col gap-[14px]">
      <Card title="Live context">
        <dl className="flex flex-col gap-2.5 text-[12px]">
          {rows.map(([label, value]) => (
            <div key={label} className="flex justify-between">
              <dt className="text-mute">{label}</dt>
              <dd className="font-mono text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <Card title="Sources Suryaa can check">
        <ul className="flex flex-col gap-2 text-[12px] text-ink-2">
          {[
            'Inverter live data',
            'Battery profile',
            'Home load history',
            'Your documents',
            'Weather forecast',
          ].map((s) => (
            <li key={s} className="flex items-center gap-2">
              <span className="size-1.5 rounded-full bg-success" /> {s}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}

export default function SuryaaPage() {
  const dispatch = useAppDispatch()
  const turns = useAppSelector(selectTurns)
  const [params, setParams] = useSearchParams()
  const asked = useRef(false)

  useEffect(() => {
    const q = params.get('q')
    if (!q || asked.current) return
    asked.current = true
    void dispatch(askSuryaa(q))
    setParams({}, { replace: true })
  }, [params, setParams, dispatch])

  return (
    <>
      <PageHeader title="Ask Suryaa" subtitle="Plain answers with real numbers from your own system." />
      <div className="grid gap-[14px] lg:grid-cols-[220px_minmax(0,1fr)] 2xl:grid-cols-[220px_minmax(0,1fr)_250px]">
        <div className="hidden lg:block">
          <History />
        </div>
        <section className="app-card flex min-h-[620px] min-w-0 flex-col p-4 sm:p-5">
          <div className="flex-1">
            {turns.length ? (
              <Thread />
            ) : (
              <EmptyState
                icon={<SuryaaOrb size={40} />}
                title="What would you like to know?"
                body="Ask about your battery, bills, appliances or anything your inverter is telling you."
                className="py-16"
              />
            )}
          </div>
          <div className="mt-5 border-t border-line pt-4">
            <Composer />
          </div>
        </section>
        <div className="hidden 2xl:block">
          <Context />
        </div>
      </div>
    </>
  )
}
