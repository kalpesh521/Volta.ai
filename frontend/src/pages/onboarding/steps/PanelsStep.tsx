import { Controller, useFormContext } from 'react-hook-form'
import { PANEL_TYPES, SYSTEM_TYPES } from '@/api/endpoints/onboarding'
import { ChoiceCards } from '@/components/app/Choice'
import { Field, Input, InputAdornment } from '@/components/app/Field'
import type { WizardValues } from '@/features/onboarding/wizardSchema'

const PANEL_LABELS: Record<(typeof PANEL_TYPES)[number], string> = {
  Monocrystalline: 'Mono-crystalline',
  Polycrystalline: 'Poly-crystalline',
  'Thin-film': 'Thin-film',
  Bifacial: 'Bifacial',
}

const SYSTEM_HELP: Record<(typeof SYSTEM_TYPES)[number], string> = {
  'On-grid': 'Connected to the grid with no battery. We’ll skip the battery step.',
  Hybrid: 'Uses a battery for backup and stays connected to the grid. The next steps ask about both.',
  'Off-grid': 'Runs on panels and battery only. We’ll skip the grid step.',
}

export function PanelsStep() {
  const {
    control,
    register,
    formState: { errors },
    watch,
  } = useFormContext<WizardValues>()
  const systemType = watch('system_type')
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <p className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">Panel type</p>
        <Controller
          control={control}
          name="panel_type"
          render={({ field }) => (
            <ChoiceCards
              name="Panel type"
              value={field.value}
              onChange={field.onChange}
              options={PANEL_TYPES.map((value) => ({ value, label: PANEL_LABELS[value] }))}
            />
          )}
        />
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Number of panels" error={errors.panel_qty?.message}>
          {(id, d) => (
            <InputAdornment suffix="panels">
              <Input
                id={id}
                type="number"
                inputMode="numeric"
                min={1}
                aria-invalid={!!errors.panel_qty}
                aria-describedby={d}
                {...register('panel_qty', { valueAsNumber: true })}
              />
            </InputAdornment>
          )}
        </Field>
        <Field label="Average monthly bill · optional" error={errors.avg_monthly_bill?.message}>
          {(id, d) => (
            <InputAdornment prefix="₹">
              <Input
                id={id}
                type="number"
                inputMode="decimal"
                min={0}
                placeholder="2,000"
                aria-describedby={d}
                {...register('avg_monthly_bill', { valueAsNumber: true })}
              />
            </InputAdornment>
          )}
        </Field>
      </div>
      <div className="flex flex-col gap-3">
        <p className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">System type</p>
        <Controller
          control={control}
          name="system_type"
          render={({ field }) => (
            <ChoiceCards
              name="System type"
              columns="grid-cols-1 sm:grid-cols-3"
              value={field.value}
              onChange={field.onChange}
              options={SYSTEM_TYPES.map((value) => ({ value, label: value }))}
            />
          )}
        />
        <p className="text-[12px] text-mute">{SYSTEM_HELP[systemType]}</p>
      </div>
      <Field label="Location · optional" error={errors.location?.message}>
        {(id, d) => (
          <Input
            id={id}
            autoComplete="address-level2"
            placeholder="Pune, Maharashtra"
            aria-describedby={d}
            {...register('location')}
          />
        )}
      </Field>
    </div>
  )
}
