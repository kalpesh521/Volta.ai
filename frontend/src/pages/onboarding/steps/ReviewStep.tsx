import { useFormContext } from 'react-hook-form'
import type { WizardValues } from '@/features/onboarding/wizardSchema'
import { APPLIANCE_LABELS, GOAL_LABELS } from '@/features/onboarding/wizardSchema'
import { needsBattery, needsGrid, type WizardStep } from '@/features/onboarding/steps'
import { formatInr } from '@/lib/format'

type Row = { label: string; value: string }

function Section({ title, rows, onEdit }: { title: string; rows: Row[]; onEdit: () => void }) {
  return (
    <section className="rounded-[12px] border border-line p-4">
      <header className="mb-3 flex items-center justify-between">
        <h3 className="text-[13px] font-semibold text-ink">{title}</h3>
        <button
          type="button"
          onClick={onEdit}
          aria-label={`Edit ${title.toLowerCase()}`}
          className="min-h-9 px-2 text-[12px] text-accent-ink hover:underline"
        >
          Edit
        </button>
      </header>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[12px]">
        {rows.map((row) => (
          <div key={row.label} className="contents">
            <dt className="text-mute">{row.label}</dt>
            <dd className="text-right text-ink">{row.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

export function ReviewStep({ onEdit }: { onEdit: (step: WizardStep) => void }) {
  const { getValues } = useFormContext<WizardValues>()
  const v = getValues()
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Section
        title="Solar panels"
        onEdit={() => onEdit('panels')}
        rows={[
          { label: 'Panels', value: `${v.panel_qty} × ${v.panel_type}` },
          { label: 'System', value: v.system_type },
          { label: 'Location', value: v.location || '—' },
          { label: 'Monthly bill', value: v.avg_monthly_bill ? formatInr(v.avg_monthly_bill) : '—' },
        ]}
      />
      <Section
        title="Inverter"
        onEdit={() => onEdit('inverter')}
        rows={[
          { label: 'Brand', value: v.inverter_brand },
          { label: 'Capacity', value: `${v.inverter_capacity_kw} kW` },
          { label: 'Goal', value: GOAL_LABELS[v.primary_goal].title },
        ]}
      />
      {needsBattery(v.system_type) && (
        <Section
          title="Battery & backup"
          onEdit={() => onEdit('battery')}
          rows={[
            { label: 'Capacity', value: `${v.battery_capacity_kwh} kWh` },
            { label: 'Backup', value: v.backup_hours === 8 ? '8 h+' : `~${v.backup_hours} h` },
            { label: 'Reserve', value: `${v.reserve_pct}%` },
          ]}
        />
      )}
      {needsGrid(v.system_type) && (
        <Section
          title="Grid & tariff"
          onEdit={() => onEdit('grid')}
          rows={[
            { label: 'Meter', value: v.meter_type },
            { label: 'Tariff', value: v.tariff_type },
            { label: 'Sanctioned load', value: `${v.sanctioned_load_kw} kW` },
            { label: 'DISCOM', value: v.discom || '—' },
          ]}
        />
      )}
      <Section
        title="Appliances"
        onEdit={() => onEdit('appliances')}
        rows={
          v.appliances.length
            ? v.appliances.map((a) => ({
                label: APPLIANCE_LABELS[a.appliance_key],
                value: a.is_critical ? 'Critical' : 'Flexible',
              }))
            : [{ label: 'None selected', value: '—' }]
        }
      />
    </div>
  )
}
