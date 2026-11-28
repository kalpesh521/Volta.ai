import { Link } from 'react-router'
import { useAppSelector } from '@/app/hooks'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Skeleton } from '@/components/app/States'
import { selectUser } from '@/features/auth/authSlice'
import { useHomes, useOnboardingSummary } from '@/features/onboarding/queries'

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-line py-3 text-[13px] last:border-0">
      <dt className="text-mute">{label}</dt>
      <dd className="text-right text-ink">{value}</dd>
    </div>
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
        <Card title="Your home">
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
