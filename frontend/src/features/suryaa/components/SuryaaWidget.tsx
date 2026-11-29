import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { CloseIcon, EditIcon, ExpandIcon, MinimizeIcon, ShieldIcon } from '@/components/ui/icons'
import { selectUser } from '@/features/auth/authSlice'
import { useLiveSocketStatus } from '@/features/energy/liveSocketContext'
import { useLiveEnergy } from '@/features/energy/queries'
import { selectSuryaaDrawerOpen, suryaaDrawerToggled } from '@/features/ui/uiSlice'
import { cn } from '@/lib/cn'
import { formatNumber } from '@/lib/format'
import { EASE_OUT_EXPO } from '@/lib/motion'
import { useSuggestedPrompts, useSystemKind } from '../hooks'
import { askSuryaa, newConversation, selectSuryaaPending, selectTurns } from '../suryaaSlice'
import { Composer } from './Composer'
import { Thread } from './Thread'

function Welcome() {
  const dispatch = useAppDispatch()
  const user = useAppSelector(selectUser)
  const pending = useAppSelector(selectSuryaaPending)
  const { data: live } = useLiveEnergy()
  const quickAsks = useSuggestedPrompts(4)
  const kind = useSystemKind()
  const stats = live
    ? [
        { label: 'Solar', value: `${formatNumber(live.solar.power_kw, 2)} kW`, tone: 'text-solar' },
        { label: 'Battery', value: `${Math.round(live.battery.soc_percent)}%`, tone: 'text-volta' },
        { label: 'Home', value: `${formatNumber(live.load.power_kw, 2)} kW`, tone: 'text-ink' },
      ].filter((stat) => stat.label !== 'Battery' || kind !== 'on_grid')
    : []

  return (
    <div className="flex flex-col gap-5 py-2">
      <div className="animate-[fadeIn_400ms_ease-out]">
        <p className="font-display text-[22px] leading-tight font-semibold tracking-[-0.02em] text-ink">
          Hi {user?.name.split(' ')[0] ?? 'there'},
        </p>
        <p className="mt-1 text-[13px] text-ink-2">
          Ask me anything about your energy. I answer from your live system data.
        </p>
      </div>
      {stats.length > 0 && (
        <ul className="grid auto-cols-fr grid-flow-col gap-2">
          {stats.map((stat, i) => (
            <li
              key={stat.label}
              className="animate-[fadeIn_400ms_ease-out_both] rounded-[12px] border border-line bg-field/60 px-3 py-2.5"
              style={{ animationDelay: `${80 + i * 60}ms` }}
            >
              <p className="text-[10px] tracking-[0.06em] text-mute uppercase">{stat.label}</p>
              <p className={cn('mt-0.5 font-mono text-[14px]', stat.tone)}>{stat.value}</p>
            </li>
          ))}
        </ul>
      )}
      <div>
        <p className="mb-2 text-[10px] tracking-[0.12em] text-mute uppercase">Try asking</p>
        <ul className="flex flex-col gap-2">
          {quickAsks.map((question, i) => (
            <li
              key={question}
              className="animate-[fadeIn_400ms_ease-out_both]"
              style={{ animationDelay: `${200 + i * 60}ms` }}
            >
              <button
                type="button"
                disabled={pending}
                onClick={() => void dispatch(askSuryaa(question))}
                className="group flex min-h-11 w-full items-center justify-between gap-3 rounded-[12px] border border-line px-3.5 text-left text-[13px] text-ink-2 transition-colors hover:border-volta/40 hover:bg-volta/[0.06] hover:text-ink"
              >
                {question}
                <span
                  aria-hidden
                  className="text-accent-ink opacity-0 transition-[opacity,transform] duration-300 group-hover:translate-x-0.5 group-hover:opacity-100"
                >
                  →
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <p className="flex items-start gap-2 text-[11px] text-mute">
        <ShieldIcon size={14} className="mt-px shrink-0 text-success" />
        Suryaa never switches an appliance without your confirmation.
      </p>
    </div>
  )
}

function StatusLine() {
  const socket = useLiveSocketStatus()
  const live = socket.status === 'live'
  return (
    <span className="flex items-center gap-1.5 text-[11px] text-ink-2">
      <span
        className={cn('size-1.5 rounded-full', live ? 'bg-success shadow-[0_0_8px_#3DBE8B]' : 'bg-solar')}
      />
      {live ? 'Online · reading live data' : 'Online · connecting to your system'}
    </span>
  )
}

export function SuryaaWidget() {
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const open = useAppSelector(selectSuryaaDrawerOpen)
  const turns = useAppSelector(selectTurns)
  const reduced = useReducedMotion()
  const launcher = useRef<HTMLButtonElement>(null)
  const composerInput = useRef<HTMLInputElement>(null)
  const answered = turns.filter((turn) => turn.role === 'assistant' && turn.status === 'done').length
  const [seen, setSeen] = useState(answered)
  const unread = !open && answered > seen

  if (pathname.startsWith('/app/suryaa')) return null

  const setOpen = (next: boolean) => {
    setSeen(answered)
    dispatch(suryaaDrawerToggled(next))
    if (!next) launcher.current?.focus()
  }

  return (
    <>
      <AnimatePresence>
        {open && (
          <motion.section
            role="dialog"
            aria-label="Chat with Suryaa"
            initial={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.92, y: 24 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.94, y: 16 }}
            transition={{ duration: 0.38, ease: EASE_OUT_EXPO }}
            style={{ transformOrigin: 'bottom right' }}
            onKeyDown={(event) => event.key === 'Escape' && setOpen(false)}
            className="fixed inset-0 z-[60] flex flex-col overflow-hidden bg-bg md:inset-auto md:right-6 md:bottom-[100px] md:h-[min(660px,calc(100dvh-140px))] md:w-[410px] md:rounded-[22px] md:border md:border-line md:bg-surface/95 md:shadow-[0_30px_80px_-20px_rgba(0,0,0,0.7),0_0_0_1px_rgba(255,106,19,0.08)] md:backdrop-blur-xl"
          >
            <header className="relative flex items-center gap-3 overflow-hidden border-b border-line px-4 pt-[max(14px,env(safe-area-inset-top))] pb-3.5">
              <div
                aria-hidden
                className="pointer-events-none absolute -top-16 -left-10 size-48 rounded-full bg-[radial-gradient(circle,rgba(255,140,30,0.28),transparent_65%)]"
              />
              <SuryaaOrb size={38} className="relative" />
              <div className="relative min-w-0 flex-1">
                <p className="flex items-center gap-1.5 text-[15px] font-semibold text-ink">
                  Suryaa <span className="text-[12px] text-solar">✦</span>
                </p>
                <StatusLine />
              </div>
              <div className="relative flex items-center">
                <button
                  type="button"
                  title="New conversation"
                  aria-label="New conversation"
                  onClick={() => {
                    dispatch(newConversation())
                    composerInput.current?.focus()
                  }}
                  className="grid size-9 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink"
                >
                  <EditIcon size={16} />
                </button>
                <button
                  type="button"
                  title="Open full chat"
                  aria-label="Open full chat"
                  onClick={() => {
                    setOpen(false)
                    navigate('/app/suryaa')
                  }}
                  className="hidden size-9 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink md:grid"
                >
                  <ExpandIcon size={15} />
                </button>
                <button
                  type="button"
                  title="Minimise"
                  aria-label="Minimise chat"
                  onClick={() => setOpen(false)}
                  className="grid size-9 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink"
                >
                  <span className="md:hidden">
                    <CloseIcon size={18} />
                  </span>
                  <span className="hidden md:block">
                    <MinimizeIcon size={16} />
                  </span>
                </button>
              </div>
            </header>
            <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-4" data-lenis-prevent>
              {turns.length ? <Thread /> : <Welcome />}
            </div>
            <div className="border-t border-line px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))]">
              <Composer showSuggestions={false} autoFocus inputRef={composerInput} />
            </div>
          </motion.section>
        )}
      </AnimatePresence>

      <motion.button
        ref={launcher}
        type="button"
        onClick={() => setOpen(!open)}
        aria-label={open ? 'Close Suryaa' : 'Ask Suryaa'}
        aria-expanded={open}
        initial={reduced ? false : { scale: 0, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ delay: 0.6, type: 'spring', stiffness: 260, damping: 20 }}
        whileHover={reduced ? undefined : { scale: 1.06 }}
        whileTap={{ scale: 0.94 }}
        className="group fixed right-6 bottom-6 z-[61] hidden md:block"
      >
        {!open && (
          <>
            <span
              aria-hidden
              className="absolute inset-0 rounded-full bg-volta/40"
              style={{ animation: 'halo 2.8s ease-out infinite' }}
            />
            <span className="pointer-events-none absolute top-1/2 right-[calc(100%+12px)] -translate-y-1/2 translate-x-2 rounded-full border border-line bg-surface/95 px-3.5 py-2 text-[12px] font-medium whitespace-nowrap text-ink opacity-0 shadow-card backdrop-blur-md transition-[opacity,transform] duration-300 group-hover:translate-x-0 group-hover:opacity-100">
              Ask Suryaa about your energy
            </span>
          </>
        )}
        <span className="relative grid size-[62px] place-items-center rounded-full bg-[conic-gradient(from_0deg,#FFC72C,#FF6A13,#E85500,#FFE08A,#FFC72C)] p-[2px] shadow-[0_12px_40px_-6px_rgba(255,106,19,0.65)]">
          <span
            aria-hidden
            className="absolute inset-0 animate-[spin_6s_linear_infinite] rounded-full bg-[conic-gradient(from_0deg,transparent,rgba(255,255,255,0.55),transparent_30%)]"
          />
          <span className="relative grid size-full place-items-center rounded-full bg-bg">
            <AnimatePresence mode="wait" initial={false}>
              {open ? (
                <motion.span
                  key="close"
                  initial={{ rotate: -90, opacity: 0 }}
                  animate={{ rotate: 0, opacity: 1 }}
                  exit={{ rotate: 90, opacity: 0 }}
                  className="text-ink"
                >
                  <CloseIcon size={22} />
                </motion.span>
              ) : (
                <motion.span
                  key="orb"
                  initial={{ scale: 0.6, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  exit={{ scale: 0.6, opacity: 0 }}
                >
                  <SuryaaOrb size={44} />
                </motion.span>
              )}
            </AnimatePresence>
          </span>
        </span>
        {unread && (
          <span
            className="absolute -top-0.5 -right-0.5 size-4 rounded-full border-2 border-bg bg-danger"
            aria-label="New answer"
          />
        )}
      </motion.button>
    </>
  )
}
