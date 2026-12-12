import { useFieldArray, useFormContext } from 'react-hook-form'
import { APPLIANCE_KEYS, type ApplianceKey } from '@/api/endpoints/onboarding'
import { Toggle } from '@/components/ui/Toggle'
import {
  CarIcon,
  FanIcon,
  FridgeIcon,
  LockIcon,
  PumpIcon,
  WasherIcon,
  WaterIcon,
} from '@/components/ui/icons'
import { APPLIANCE_LABELS, type WizardValues } from '@/features/onboarding/wizardSchema'
import { cn } from '@/lib/cn'

const ICONS: Record<ApplianceKey, typeof CarIcon> = {
  wash: WasherIcon,
  heater: WaterIcon,
  ev: CarIcon,
  pump: PumpIcon,
  ac: FanIcon,
  fridge: FridgeIcon,
}

export function AppliancesStep() {
  const { control } = useFormContext<WizardValues>()
  const { fields, append, remove, update } = useFieldArray({ control, name: 'appliances' })

  return (
    <div className="flex flex-col gap-4">
      <p className="text-[12px] text-mute">
        Pick what you have. Mark anything that must never be switched off automatically as critical.
      </p>
      <ul className="grid gap-3 sm:grid-cols-2">
        {APPLIANCE_KEYS.map((key) => {
          const index = fields.findIndex((item) => item.appliance_key === key)
          const selected = index !== -1
          const critical = selected && fields[index]!.is_critical
          const Icon = ICONS[key]
          return (
            <li
              key={key}
              className={cn(
                'flex flex-col gap-3 rounded-[12px] border p-4 transition-colors',
                selected ? 'border-volta/60 bg-volta/[0.06]' : 'border-line',
              )}
            >
              <label className="flex min-h-11 cursor-pointer items-center gap-3">
                <input
                  type="checkbox"
                  className="size-4 accent-volta"
                  checked={selected}
                  onChange={() =>
                    selected ? remove(index) : append({ appliance_key: key, is_critical: key === 'fridge' })
                  }
                />
                <span className="text-accent-ink">
                  <Icon size={20} />
                </span>
                <span className="text-[13px] font-semibold text-ink">{APPLIANCE_LABELS[key]}</span>
              </label>
              {selected && (
                <div className="flex items-center justify-between gap-3 border-t border-line pt-3">
                  <span className="flex items-center gap-2 text-[12px] text-ink-2">
                    <LockIcon size={14} className={critical ? 'text-volta-ink' : 'text-mute'} />
                    Critical · never auto-off
                  </span>
                  <Toggle
                    checked={critical}
                    label={`${APPLIANCE_LABELS[key]} is critical`}
                    onChange={(value) => update(index, { appliance_key: key, is_critical: value })}
                  />
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
