import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from 'react'
import { useNavigate } from 'react-router'
import { Badge } from '@/components/app/Badge'
import { CheckIcon, ChevronDownIcon, HomeIcon, PlusIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { ADD_HOME_PATH, homeChipLabel, homeLabel, homeSystemLabel } from './activeHome'
import { useHomesView, useSwitchHome } from './useHomesView'

const itemSelector = '[data-home-item]'

export function HomeSwitcher({ className }: { className?: string }) {
  const [open, setOpen] = useState(false)
  // Phones: the panel is pinned full-width under the trigger (fixed), so it never overflows the viewport.
  const [panelTop, setPanelTop] = useState(0)
  const { homes, active, activeId, summaryFor } = useHomesView(open)
  const switchHome = useSwitchHome()
  const navigate = useNavigate()
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const panelId = useId()

  const close = useCallback((restoreFocus = true) => {
    setOpen(false)
    if (restoreFocus) trigger.current?.focus()
  }, [])

  useEffect(() => {
    if (!open) return
    const items = panel.current?.querySelectorAll<HTMLElement>(itemSelector)
    const current = panel.current?.querySelector<HTMLElement>('[aria-current="true"]')
    ;(current ?? items?.[0])?.focus()
    const onPointerDown = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  if (!active) return null

  const onPanelKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(panel.current?.querySelectorAll<HTMLElement>(itemSelector) ?? [])
    const index = items.indexOf(document.activeElement as HTMLElement)
    const focusAt = (next: number) => items[(next + items.length) % items.length]?.focus()
    if (event.key === 'Escape') {
      event.preventDefault()
      close()
    } else if (event.key === 'ArrowDown') {
      event.preventDefault()
      focusAt(index + 1)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      focusAt(index < 0 ? items.length - 1 : index - 1)
    } else if (event.key === 'Home') {
      event.preventDefault()
      focusAt(0)
    } else if (event.key === 'End') {
      event.preventDefault()
      focusAt(items.length - 1)
    } else if (event.key === 'Tab') {
      close(false)
    }
  }

  const openPanel = () => {
    setPanelTop((trigger.current?.getBoundingClientRect().bottom ?? 56) + 8)
    setOpen(true)
  }

  const chipLabel = homeChipLabel(active, homes, summaryFor(active))

  return (
    <div ref={root} className={cn('relative min-w-0', className)}>
      <button
        ref={trigger}
        type="button"
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`${chipLabel}, switch home`}
        onClick={() => (open ? setOpen(false) : openPanel())}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' && !open) {
            event.preventDefault()
            openPanel()
          }
        }}
        className={cn(
          'inline-flex h-9 max-w-[104px] items-center gap-1.5 rounded-[9px] border border-line bg-surface px-2.5 text-[11px] text-ink-2 transition-colors hover:border-line-strong hover:text-ink sm:max-w-[220px] lg:max-w-none',
          open && 'border-line-strong text-ink',
        )}
      >
        <HomeIcon size={14} className="shrink-0 text-mute" />
        <span className="truncate lg:hidden">{homeLabel(active, homes)}</span>
        <span className="hidden truncate lg:inline">{chipLabel}</span>
        <ChevronDownIcon size={13} className={cn('shrink-0 transition-transform', open && 'rotate-180')} />
      </button>

      {open && (
        <div
          ref={panel}
          id={panelId}
          onKeyDown={onPanelKeyDown}
          style={{ '--panel-top': `${panelTop}px` } as CSSProperties}
          className="fixed inset-x-4 top-(--panel-top) z-50 sm:top-full sm:mt-2 rounded-[16px] border border-line bg-surface p-1.5 shadow-card sm:absolute sm:inset-x-auto sm:right-0 sm:w-[340px]"
        >
          <p className="px-3 pt-2 pb-1.5 text-[10px] font-medium tracking-[0.14em] text-eyebrow uppercase">
            {homes.length > 1 ? 'Your homes' : 'Your home'}
          </p>
          <ul aria-label="Your homes" className="flex flex-col gap-0.5">
            {homes.map((home) => {
              const current = home.household_id === activeId
              const label = homeLabel(home, homes)
              return (
                <li key={home.household_id}>
                  <button
                    type="button"
                    data-home-item
                    aria-current={current ? 'true' : undefined}
                    onClick={() => {
                      close(current)
                      if (!current || !home.is_complete) switchHome(home, homes)
                    }}
                    className={cn(
                      'flex min-h-12 w-full items-center gap-3 rounded-[11px] px-3 py-2 text-left outline-none hover:bg-surface-2 focus-visible:bg-surface-2 focus-visible:ring-1 focus-visible:ring-volta/60',
                      current && 'bg-surface-2/60',
                    )}
                  >
                    <span
                      aria-hidden
                      className={cn(
                        'grid size-8 shrink-0 place-items-center rounded-[9px] border',
                        current ? 'border-volta/40 bg-volta/10 text-accent-ink' : 'border-line text-mute',
                      )}
                    >
                      <HomeIcon size={15} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1.5">
                        <span className="truncate text-[13px] text-ink">{label}</span>
                        {home.is_primary && <Badge tone="orange">Primary</Badge>}
                        {!home.is_complete && <Badge tone="yellow">Not set up</Badge>}
                      </span>
                      <span className="block truncate text-[11px] text-mute">
                        {home.is_complete
                          ? homeSystemLabel(home, summaryFor(home))
                          : `${home.system_type} · Continue setup`}
                      </span>
                    </span>
                    {current && <CheckIcon size={15} className="shrink-0 text-accent-ink" />}
                    {current && <span className="sr-only">(current home)</span>}
                  </button>
                </li>
              )
            })}
          </ul>
          <div className="mt-1.5 border-t border-line pt-1.5">
            <button
              type="button"
              data-home-item
              onClick={() => {
                close(false)
                navigate(ADD_HOME_PATH)
              }}
              className="flex min-h-11 w-full items-center gap-3 rounded-[11px] px-3 text-left text-[13px] text-ink-2 outline-none hover:bg-surface-2 hover:text-ink focus-visible:bg-surface-2 focus-visible:ring-1 focus-visible:ring-volta/60"
            >
              <span
                aria-hidden
                className="grid size-8 place-items-center rounded-[9px] border border-dashed border-line-strong"
              >
                <PlusIcon size={15} />
              </span>
              Add another home
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
