import { NavLink, Outlet } from 'react-router'
import { PageHeader } from '@/components/app/PageHeader'
import { cn } from '@/lib/cn'

const TABS = [
  { to: '/app/settings', label: 'Profile & home', end: true },
  { to: '/app/settings/connection', label: 'Solar system connection' },
  { to: '/app/settings/tariff', label: 'Tariff' },
  { to: '/app/settings/notifications', label: 'Notifications' },
  { to: '/app/settings/access', label: 'Privacy & data' },
  { to: '/app/settings/ai-apps', label: 'AI apps' },
]

export default function SettingsLayout() {
  return (
    <>
      <PageHeader title="Settings" subtitle="Your profile, home, inverter connection, tariff, notifications, privacy and connected AI apps." />
      <div className="grid gap-[14px] lg:grid-cols-[210px_1fr]">
        <nav aria-label="Settings" className="flex gap-2 overflow-x-auto scrollbar-none lg:flex-col lg:gap-1">
          {TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                cn(
                  'flex min-h-11 shrink-0 items-center rounded-[11px] border px-3.5 text-[13px] whitespace-nowrap',
                  isActive
                    ? 'border-volta/30 bg-volta/12 text-ink'
                    : 'border-transparent text-ink-2 hover:bg-surface-2/60',
                )
              }
            >
              {tab.label}
            </NavLink>
          ))}
        </nav>
        <div className="min-w-0">
          <Outlet />
        </div>
      </div>
    </>
  )
}
