import { Link } from 'react-router'
import { errorMessage } from '@/api/errors'
import { useAppSelector } from '@/app/hooks'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Skeleton, Spinner } from '@/components/app/States'
import { Button, ButtonLink } from '@/components/ui/Button'
import { HomeIcon, PlusIcon } from '@/components/ui/icons'
import { selectUser } from '@/features/auth/authSlice'
import { ADD_HOME_PATH, homeLabel, homeSystemLabel } from '@/features/household/activeHome'
import { useHomesView, useSwitchHome } from '@/features/household/useHomesView'
import { useHomeMutations, useHomes, useOnboardingSummary } from '@/features/onboarding/queries'
import { cn } from '@/lib/cn'

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-line py-3 text-[13px] last:border-0">
      <dt className="text-mute">{label}</dt>
      <dd className="text-right text-ink">{value}</dd>
    </div>
  )
}

function YourHomes() {
  const { homes, activeId, isPending, summaryFor } = useHomesView(true)
  const switchHome = useSwitchHome()
  const { setPrimary } = useHomeMutations()
  const pendingId = setPrimary.isPending ? setPrimary.variables : null

  return (
    <Card
      title="Your homes"
      action={
        <ButtonLink href={ADD_HOME_PATH} variant="subtle" size="xs" icon={<PlusIcon size={13} />}>
          Add another home
        </ButtonLink>
      }
    >
      {isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : (
        <ul className="flex flex-col">
          {homes.map((home) => {
            const current = home.household_id === activeId
            const label = homeLabel(home, homes)
            return (
              <li
                key={home.household_id}
                aria-current={current ? 'true' : undefined}
                className="flex flex-col gap-3 border-b border-line py-3 last:border-0 sm:flex-row sm:items-center"
              >
                <div className="flex min-w-0 flex-1 items-center gap-3">
                  <span
                    aria-hidden
                    className={cn(
                      'grid size-9 shrink-0 place-items-center rounded-[10px] border',
                      current ? 'border-volta/40 bg-volta/10 text-accent-ink' : 'border-line text-mute',
                    )}
                  >
                    <HomeIcon size={16} />
                  </span>
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-1.5 text-[13px] text-ink">
                      <span className="truncate">{label}</span>
                      {home.is_primary && <Badge tone="orange">Primary</Badge>}
                      {!home.is_complete && <Badge tone="yellow">Not set up</Badge>}
                      {current && <Badge>Viewing</Badge>}
                    </p>
                    <p className="truncate text-[11px] text-mute">
                      {homeSystemLabel(home, summaryFor(home))}
                      {home.location && home.location !== label ? ` · ${home.location}` : ''}
                    </p>
                  </div>
                </div>
                <div className="flex shrink-0 gap-2 pl-12 sm:pl-0">
                  {!home.is_primary && (
                    <Button
                      variant="ghost"
                      size="xs"
                      disabled={!home.is_complete || setPrimary.isPending}
                      title={home.is_complete ? undefined : 'Finish setting up this home first'}
                      onClick={() => setPrimary.mutate(home.household_id)}
                      icon={pendingId === home.household_id ? <Spinner className="size-3" /> : undefined}
                      aria-label={`Make ${label} your primary home`}
                    >
                      Make primary
                    </Button>
                  )}
                  {(!current || !home.is_complete) && (
                    <Button
                      variant="subtle"
                      size="xs"
                      onClick={() => switchHome(home, homes)}
                      aria-label={home.is_complete ? `Switch to ${label}` : `Continue setting up ${label}`}
                    >
                      {home.is_complete ? 'Switch to' : 'Continue setup'}
                    </Button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {setPrimary.isError && (
        <p role="alert" className="mt-3 text-[12px] text-danger">
          {errorMessage(setPrimary.error, 'We couldn’t change your primary home. Please try again.')}
        </p>
      )}
      <p className="mt-3 text-[11px] text-mute">
        Your primary home opens by default, for example when you sign in on a new device.
      </p>
    </Card>
  )
}

export default function ProfileSettings() {
  const user = useAppSelector(selectUser)
  const { data: summary, isPending } = useOnboardingSummary()
  const { data: homes } = useHomes()
  const system = summary?.system
  return (
    <div className="flex flex-col gap-[14px]">
      <div className="grid gap-[14px] xl:grid-cols-2">
        <Card
          title="Profile details"
          action={
            user?.email_verified ? (
              <Badge tone="green">Verified</Badge>
            ) : (
              <Link to="/verify-email" className="text-[11px] text-accent-ink">
                Verify email
              </Link>
            )
          }
        >
          <dl>
            <Row label="Name" value={user?.name} />
            <Row label="Email" value={user?.email} />
            <Row label="Role" value="Owner" />
            <Row
              label="Member since"
              value={
                user
                  ? new Date(user.created_at).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' })
                  : '—'
              }
            />
          </dl>
          <p className="mt-3 text-[11px] text-mute">
            Name and password changes are coming soon. Use “Forgot password” on the sign-in page to reset it.
          </p>
        </Card>
        <Card title="Current home">
          {isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : (
            <dl>
              <Row label="Location" value={system?.location ?? '—'} />
              <Row
                label="System"
                value={system ? `${system.inverter_capacity_kw} kW ${system.system_type}` : '—'}
              />
              <Row label="Inverter" value={system?.inverter_brand} />
              <Row label="Panels" value={system ? `${system.panel_qty} × ${system.panel_type}` : '—'} />
              <Row
                label="Battery"
                value={
                  summary?.battery
                    ? `${summary.battery.battery_capacity_kwh} kWh · ${summary.battery.reserve_pct}% reserve`
                    : 'None'
                }
              />
              <Row label="Homes on account" value={homes?.homes.length ?? 1} />
            </dl>
          )}
        </Card>
      </div>
      <YourHomes />
      <Card title="Re-run system setup">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[12px] text-ink-2">
            Changed your battery or added panels? Review your setup and Volta recalculates everything.
          </p>
          <Link
            to="/onboarding/review"
            className="inline-flex h-9 shrink-0 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong"
          >
            Review onboarding →
          </Link>
        </div>
      </Card>
    </div>
  )
}
