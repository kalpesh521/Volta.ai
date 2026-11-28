import { zodResolver } from '@hookform/resolvers/zod'
import { useEffect } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { z } from 'zod'
import { METER_TYPES, TARIFF_TYPES } from '@/api/endpoints/onboarding'
import { errorMessage } from '@/api/errors'
import { SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { ChoiceCards } from '@/components/app/Choice'
import { Field, Input, InputAdornment } from '@/components/app/Field'
import { EmptyState, Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { useOnboardingMutations, useOnboardingSummary } from '@/features/onboarding/queries'
import { SAMPLE } from '@/mocks'

const schema = z.object({
  meter_type: z.enum(METER_TYPES),
  tariff_type: z.enum(TARIFF_TYPES),
  sanctioned_load_kw: z.number({ error: 'Enter sanctioned load' }).min(1),
  discom: z.string().max(100).optional(),
  energy_charge_inr_per_kwh: z.number({ error: 'Enter the energy charge' }).min(0),
  export_credit_inr_per_kwh: z.number({ error: 'Enter the export credit' }).min(0),
})

type Values = z.infer<typeof schema>

export default function TariffSettings() {
  const { data: summary } = useOnboardingSummary()
  const { saveGrid } = useOnboardingMutations()
  const form = useForm<Values>({ resolver: zodResolver(schema) })
  const grid = summary?.grid

  useEffect(() => {
    if (grid) form.reset({ ...grid, discom: grid.discom ?? '' })
  }, [grid, form])

  if (summary && !grid)
    return <EmptyState title="Off-grid home" body="Tariff settings apply to homes connected to the grid." />

  const { register, control, handleSubmit, formState } = form
  return (
    <form
      noValidate
      onSubmit={handleSubmit((values) => saveGrid.mutate({ ...values, discom: values.discom || null }))}
      className="grid gap-[14px] xl:grid-cols-[1fr_340px]"
    >
      <div className="flex flex-col gap-[14px]">
        <Card title="Rates">
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Energy charge" error={formState.errors.energy_charge_inr_per_kwh?.message}>
              {(id, d) => (
                <InputAdornment prefix="₹" suffix="/unit">
                  <Input
                    id={id}
                    type="number"
                    step="0.01"
                    aria-describedby={d}
                    {...register('energy_charge_inr_per_kwh', { valueAsNumber: true })}
                  />
                </InputAdornment>
              )}
            </Field>
            <Field label="Export credit" error={formState.errors.export_credit_inr_per_kwh?.message}>
              {(id, d) => (
                <InputAdornment prefix="₹" suffix="/unit">
                  <Input
                    id={id}
                    type="number"
                    step="0.01"
                    aria-describedby={d}
                    {...register('export_credit_inr_per_kwh', { valueAsNumber: true })}
                  />
                </InputAdornment>
              )}
            </Field>
            <Field label="Sanctioned load" error={formState.errors.sanctioned_load_kw?.message}>
              {(id, d) => (
                <InputAdornment suffix="kW">
                  <Input
                    id={id}
                    type="number"
                    step="0.5"
                    aria-describedby={d}
                    {...register('sanctioned_load_kw', { valueAsNumber: true })}
                  />
                </InputAdornment>
              )}
            </Field>
            <Field label="DISCOM">
              {(id) => <Input id={id} placeholder="MSEDCL" {...register('discom')} />}
            </Field>
          </div>
        </Card>
        <Card title="Metering & tariff">
          <div className="flex flex-col gap-5">
            <Controller
              control={control}
              name="meter_type"
              render={({ field }) => (
                <ChoiceCards
                  name="Meter type"
                  columns="grid-cols-1 sm:grid-cols-3"
                  value={field.value}
                  onChange={field.onChange}
                  options={METER_TYPES.map((v) => ({ value: v, label: v }))}
                />
              )}
            />
            <Controller
              control={control}
              name="tariff_type"
              render={({ field }) => (
                <ChoiceCards
                  name="Tariff type"
                  columns="grid-cols-1 sm:grid-cols-3"
                  value={field.value}
                  onChange={field.onChange}
                  options={TARIFF_TYPES.map((v) => ({ value: v, label: v }))}
                />
              )}
            />
          </div>
        </Card>
      </div>
      <div className="flex flex-col gap-[14px]">
        <Card title="Time-of-day slots" action={<SampleBadge />}>
          <ul className="flex flex-col gap-2.5">
            {SAMPLE.tariffSlots.map((slot) => (
              <li key={slot.name} className="rounded-[12px] bg-field/60 px-3 py-2.5 text-[12px]">
                <p className="flex justify-between text-ink">
                  {slot.name}
                  <span className="font-mono">₹{slot.rate.toFixed(2)}</span>
                </p>
                <p className="font-mono text-[11px] text-mute">{slot.window}</p>
              </li>
            ))}
          </ul>
        </Card>
        {saveGrid.isError && (
          <p role="alert" className="text-[12px] text-danger">
            {errorMessage(saveGrid.error)}
          </p>
        )}
        {saveGrid.isSuccess && (
          <p role="status" className="text-[12px] text-success">
            Tariff saved. Savings will use the new rates.
          </p>
        )}
        <Button
          type="submit"
          disabled={saveGrid.isPending || !formState.isDirty}
          icon={saveGrid.isPending ? <Spinner /> : undefined}
        >
          Save tariff
        </Button>
      </div>
    </form>
  )
}
