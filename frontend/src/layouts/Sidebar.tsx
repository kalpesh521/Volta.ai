import { NavLink, useLocation, useNavigate } from 'react-router'
import { BrandMark, SuryaaOrb } from '@/components/app/Brand'
import { useActivePendingActions } from '@/features/actions/queries'
import { useNotificationSummary } from '@/features/alerts/prefsQueries'
import { cn } from '@/lib/cn'
import { isAlsoActive, NAV_ITEMS } from './navigation'

export function Sidebar() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  // Unread alerts only: daily summaries and insights are updates and don't earn a badge.
  const { data: summary } = useNotificationSummary()
  const unread = summary?.unread_alerts ?? 0
  const pending = useActivePendingActions().data?.length ?? 0

  return (
    <aside className="sticky top-0 hidden h-dvh self-start w-[76px] shrink-0 flex-col border-r border-line bg-sidebar px-3 pt-6 pb-5 md:flex xl:w-[242px] xl:px-[17px] xl:pt-[25px]">
      <NavLink to="/app" aria-label="Volta overview" className="px-1.5 xl:px-0">
        <span className="xl:hidden">
          <BrandMark withName={false} />
        </span>
        <span className="hidden xl:block">
          <BrandMark />
        </span>
      </NavLink>
      <p className="mt-9 mb-3 hidden px-3 text-[10px] tracking-[0.15em] text-[#66707b] uppercase xl:block">
        Workspace
      </p>
      <nav aria-label="Main" className="mt-6 flex-1 overflow-y-auto scrollbar-none xl:mt-0">
        <ul className="flex flex-col gap-1">
          {NAV_ITEMS.map((item) => {
            const { to, label, icon: Icon, end } = item
            return (
              <li key={to}>
                <NavLink
                  to={to}
                  end={end}
                  title={label}
                  className={({ isActive }) =>
                    cn(
                      'relative flex h-11 items-center justify-center gap-[13px] rounded-[11px] border px-[13px] text-[13px] transition-colors xl:justify-start',
                      isActive || isAlsoActive(item, pathname)
                        ? 'border-volta/30 bg-[linear-gradient(90deg,rgba(255,106,19,0.25),rgba(255,106,19,0.06))] text-ink [&_svg]:text-solar-ink'
                        : 'border-transparent text-silver hover:bg-surface-2/60 hover:text-ink light:text-ink-2 light:hover:text-ink [&_svg]:text-[#9CA3AE] light:[&_svg]:text-mute',
                    )
                  }
                >
                  <Icon size={17} />
                  <span className="hidden xl:inline">{label}</span>
                  {label === 'Alerts' && unread > 0 && (
                    <span className="absolute top-2 right-2 grid min-w-[18px] place-items-center rounded-full bg-danger px-1 text-[10px] leading-[18px] text-white xl:static xl:ml-auto">
                      {unread}
                    </span>
                  )}
                  {to === '/app/actions' && pending > 0 && (
                    <span className="absolute top-2 right-2 grid min-w-[18px] place-items-center rounded-full bg-volta px-1 text-[10px] leading-[18px] font-semibold text-obsidian xl:static xl:ml-auto">
                      {pending}
                      <span className="sr-only"> waiting for confirmation</span>
                    </span>
                  )}
                </NavLink>
              </li>
            )
          })}
        </ul>
      </nav>
      <button
        type="button"
        onClick={() => navigate('/app/suryaa')}
        className="mt-4 hidden rounded-[16px] border border-[rgba(255,194,90,0.22)] p-4 text-left transition-colors hover:border-[rgba(255,194,90,0.45)] xl:block"
      >
        <span className="flex items-center gap-3">
          <SuryaaOrb size={40} />
          <span>
            <span className="block text-[10px] tracking-[0.06em] text-ink-2 uppercase">
              Your AI energy assistant
            </span>
            <span className="block text-[15px] font-semibold text-ink">
              Suryaa <span className="text-solar-ink">✦</span>
            </span>
          </span>
        </span>
        <span className="mt-3 block rounded-[20px] border border-solar/40 px-3 py-2 text-center text-[12px] text-accent-ink">
          Ask anything about your energy →
        </span>
      </button>
    </aside>
  )
}
