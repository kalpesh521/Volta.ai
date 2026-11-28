import { Controller, useFormContext } from 'react-hook-form'
import { INVERTER_BRANDS, PRIMARY_GOALS } from '@/api/endpoints/onboarding'
import { ChoiceCards } from '@/components/app/Choice'
import { Field, Input, InputAdornment, Select } from '@/components/app/Field'
import { GOAL_LABELS, type WizardValues } from '@/features/onboarding/wizardSchema'

export function InverterStep() {
  const {
    control,
    register,
    formState: { errors },
  } = useFormContext<WizardValues>()
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Inverter brand" error={errors.inverter_brand?.message}>
          {(id, d) => (
            <Select id={id} aria-describedby={d} {...register('inverter_brand')}>
              {INVERTER_BRANDS.map((brand) => (
                <option key={brand} value={brand}>
                  {brand === 'Other' ? 'Other / not sure' : brand}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="System capacity" error={errors.inverter_capacity_kw?.message}>
          {(id, d) => (
            <InputAdornment suffix="kW">
              <Input
                id={id}
                type="number"
                inputMode="decimal"
                step="0.1"
                min={1}
                aria-invalid={!!errors.inverter_capacity_kw}
                aria-describedby={d}
                {...register('inverter_capacity_kw', { valueAsNumber: true })}
              />
            </InputAdornment>
          )}
        </Field>
      </div>
      <div className="flex flex-col gap-3">
        <p className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">What matters most?</p>
        <Controller
          control={control}
          name="primary_goal"
          render={({ field }) => (
            <ChoiceCards
              name="Primary goal"
              columns="grid-cols-1 sm:grid-cols-3"
              value={field.value}
              onChange={field.onChange}
              options={PRIMARY_GOALS.map((value) => ({
                value,
                label: GOAL_LABELS[value].title,
                description: GOAL_LABELS[value].body,
              }))}
            />
          )}
        />
      </div>
    </div>
  )
}
