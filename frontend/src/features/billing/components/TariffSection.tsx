import { Link } from 'react-router'
import { StatTile } from '@/components/app/StatTile'
import { useOnboardingSummary } from '@/features/onboarding/queries'
import { energyTile, exportTile, keyTodWindow } from '../billView'

/** The home's tariff at a glance, as Volta uses it to check bills. */
export function TariffSection() {
  const { data: summary } = useOnboardingSummary()
  const grid = summary?.grid
  const tod = grid ? keyTodWindow(grid) : null
  const exported = grid ? exportTile(grid) : null
  const energy = grid ? energyTile(grid) : null

  return (
    <section aria-labelledby="tariff-heading" className="flex flex-col gap-3">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="tariff-heading" className="text-[13px] font-semibold text-ink">
          Your tariff
        </h2>
        <Link to="/app/settings/tariff" className="text-[12px] text-accent-ink hover:underline">
          Edit tariff
        </Link>
      </div>
      <div className={`grid grid-cols-2 gap-[14px] ${tod ? 'xl:grid-cols-4' : 'xl:grid-cols-3'}`}>
        <StatTile
          label="Energy charge"
          value={energy?.value ?? '—'}
          unit="/unit"
          footerTone="muted"
          footer={energy?.footer}
        />
        <StatTile
          label={exported?.label ?? 'Export credit'}
          value={exported?.value ?? '—'}
          unit={exported?.unit}
          footerTone="muted"
          footer={exported?.footer}
        />
        <StatTile
          label="Sanctioned load"
          value={grid?.sanctioned_load_kw ?? '—'}
          unit="kW"
          footerTone="muted"
          footer={grid?.discom ?? undefined}
        />
        {tod && <StatTile label={tod.title} value={tod.window} footer={tod.footer} footerTone="muted" />}
      </div>
    </section>
  )
}
