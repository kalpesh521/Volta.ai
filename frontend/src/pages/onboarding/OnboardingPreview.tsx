import { useFormContext } from 'react-hook-form'
import { SunCore } from '@/components/app/Brand'
import type { WizardValues } from '@/features/onboarding/wizardSchema'
import { needsBattery } from '@/features/onboarding/steps'
import { cn } from '@/lib/cn'

export function OnboardingPreview() {
  const { watch } = useFormContext<WizardValues>()
  const [system, capacity, location, panels, battery, appliances] = watch([
    'system_type',
    'inverter_capacity_kw',
    'location',
    'panel_qty',
    'battery_capacity_kwh',
    'appliances',
  ])
  const city = location?.split(',')[0]?.trim()
  const chips = [
    panels ? `${panels} panels` : null,
    needsBattery(system) && battery ? `${battery} kWh battery` : null,
    appliances.length ? `${appliances.length} appliances` : null,
  ].filter(Boolean) as string[]

  return (
    <aside className="hidden flex-col items-center text-center lg:flex">
      <SunCore className="w-[300px] xl:w-[340px]" />
      <p className="mt-10 text-[16px] font-semibold text-ink">Your solar home, taking shape.</p>
      <p className="mt-2 text-[11px] text-ink-2">Your preview updates as you configure your system.</p>
      <span className="mt-4 rounded-full border border-line-strong px-3 py-1.5 text-[11px] text-ink">
        {capacity || '—'} kW {system}
        {city ? ` · ${city}` : ''}
      </span>
      <ul className="mt-3 flex flex-wrap justify-center gap-2">
        {chips.map((chip, i) => (
          <li
            key={chip}
            className={cn(
              'animate-[fadeIn_400ms_ease-out_both] rounded-full bg-volta/12 px-2.5 py-1 text-[11px] text-accent-ink',
            )}
            style={{ animationDelay: `${i * 80}ms` }}
          >
            {chip}
          </li>
        ))}
      </ul>
    </aside>
  )
}
