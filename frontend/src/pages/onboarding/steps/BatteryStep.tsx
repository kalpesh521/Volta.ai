import { Controller, useFormContext } from 'react-hook-form'
import { BACKUP_HOURS } from '@/api/endpoints/onboarding'
import { ChoiceCards, Slider } from '@/components/app/Choice'
import { Field, Input, InputAdornment } from '@/components/app/Field'
import type { WizardValues } from '@/features/onboarding/wizardSchema'

export function BatteryStep() {
  const {
    control,
    register,
    formState: { errors },
  } = useFormContext<WizardValues>()
  return (
    <div className="flex flex-col gap-6">
      <Field label="Battery capacity" error={errors.battery_capacity_kwh?.message}>
        {(id, d) => (
          <InputAdornment suffix="kWh">
            <Input
              id={id}
              type="number"
              inputMode="decimal"
              step="0.5"
              min={1}
              aria-invalid={!!errors.battery_capacity_kwh}
              aria-describedby={d}
              {...register('battery_capacity_kwh', { valueAsNumber: true })}
            />
          </InputAdornment>
        )}
      </Field>
      <div className="flex flex-col gap-3">
        <p className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">Backup you need</p>
        <Controller
          control={control}
          name="backup_hours"
          render={({ field }) => (
            <ChoiceCards
              name="Backup hours"
              columns="grid-cols-3"
              value={field.value}
              onChange={field.onChange}
              options={BACKUP_HOURS.map((value) => ({ value, label: value === 8 ? '8 h+' : `~${value} h` }))}
            />
          )}
        />
      </div>
      <div className="flex flex-col gap-2">
        <p className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">Minimum reserve</p>
        <Controller
          control={control}
          name="reserve_pct"
          render={({ field }) => (
            <Slider
              label="Minimum battery reserve"
              value={field.value}
              min={5}
              max={50}
              onChange={field.onChange}
              format={(v) => `${v}%`}
            />
          )}
        />
        <p className="text-[12px] text-mute">
          Never discharge below this. Volta and every automation will respect it.
        </p>
      </div>
    </div>
  )
}
