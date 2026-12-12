import { Controller, useFormContext } from 'react-hook-form'
import { METER_TYPES, TARIFF_TYPES } from '@/api/endpoints/onboarding'
import { ChoiceCards } from '@/components/app/Choice'
import { Field, Input, InputAdornment } from '@/components/app/Field'
import type { WizardValues } from '@/features/onboarding/wizardSchema'

export function GridStep() {
  const {
    control,
    register,
    formState: { errors },
  } = useFormContext<WizardValues>()
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <p className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">Meter type</p>
        <Controller
          control={control}
          name="meter_type"
          render={({ field }) => (
            <ChoiceCards
              name="Meter type"
              columns="grid-cols-1 sm:grid-cols-3"
              value={field.value}
              onChange={field.onChange}
              options={METER_TYPES.map((value) => ({ value, label: value }))}
            />
          )}
        />
      </div>
      <div className="flex flex-col gap-3">
        <p className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">Tariff type</p>
        <Controller
          control={control}
          name="tariff_type"
          render={({ field }) => (
            <ChoiceCards
              name="Tariff type"
              columns="grid-cols-1 sm:grid-cols-3"
              value={field.value}
              onChange={field.onChange}
              options={TARIFF_TYPES.map((value) => ({ value, label: value }))}
            />
          )}
        />
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Sanctioned load" error={errors.sanctioned_load_kw?.message}>
          {(id, d) => (
            <InputAdornment suffix="kW">
              <Input
                id={id}
                type="number"
                inputMode="decimal"
                step="0.5"
                min={1}
                max={100}
                aria-invalid={!!errors.sanctioned_load_kw}
                aria-describedby={d}
                {...register('sanctioned_load_kw', { valueAsNumber: true })}
              />
            </InputAdornment>
          )}
        </Field>
        <Field label="Utility / DISCOM · optional" error={errors.discom?.message}>
          {(id, d) => <Input id={id} placeholder="MSEDCL" aria-describedby={d} {...register('discom')} />}
        </Field>
      </div>
    </div>
  )
}
