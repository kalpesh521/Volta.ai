import { zodResolver } from '@hookform/resolvers/zod'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Controller, useFieldArray, useForm, useWatch, type Control, type UseFormRegister } from 'react-hook-form'
import { SETTLEMENT_MODES } from '@/api/endpoints/onboarding'
import { errorMessage } from '@/api/errors'
import { Card } from '@/components/app/Card'
import { ChoiceCards, Segmented } from '@/components/app/Choice'
import { Field, Input, InputAdornment, Select } from '@/components/app/Field'
import { EmptyState, Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { Toggle } from '@/components/ui/Toggle'
import { billingKeys, useTariffPresets } from '@/features/billing/queries'
import {
  formFromGrid,
  formFromPreset,
  gridBodyFromForm,
  SETTLEMENT_LABELS,
  tariffProblems,
  tariffSchema,
  tariffWarnings,
  type TariffFormInput,
  type TariffFormValues,
} from '@/features/billing/tariffForm'
import { useOnboardingMutations, useOnboardingSummary } from '@/features/onboarding/queries'

type Form = { control: Control<TariffFormInput, unknown, TariffFormValues>; register: UseFormRegister<TariffFormInput> }

function Rupees({ id, d, suffix = '/unit', ...rest }: { id: string; d?: string; suffix?: string } & ReturnType<UseFormRegister<TariffFormInput>>) {
  return (
    <InputAdornment prefix="₹" suffix={suffix}>
      <Input id={id} type="number" step="0.01" inputMode="decimal" aria-describedby={d} {...rest} />
    </InputAdornment>
  )
}

function SlabEditor({ control, register }: Form) {
  const { fields, append, remove } = useFieldArray({ control, name: 'slabs' })
  return (
    <div className="flex flex-col gap-2.5">
      {fields.map((field, i) => {
        const last = i === fields.length - 1
        return (
          <div key={field.id} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2.5">
            <Field label={i === 0 ? 'First' : last ? 'Above that' : 'Up to'}>
              {(id) =>
                last ? (
                  <p id={id} className="flex h-[46px] items-center text-[13px] text-mute">
                    every unit above
                  </p>
                ) : (
                  <InputAdornment suffix="units">
                    <Input id={id} type="number" step="1" inputMode="numeric" {...register(`slabs.${i}.upto_kwh`)} />
                  </InputAdornment>
                )
              }
            </Field>
            <Field label="Rate">{(id) => <Rupees id={id} {...register(`slabs.${i}.rate`)} />}</Field>
            <Button
              size="xs"
              variant="subtle"
              onClick={() => remove(i)}
              disabled={fields.length <= 2}
              aria-label={`Remove slab ${i + 1}`}
            >
              Remove
            </Button>
          </div>
        )
      })}
      <Button
        size="xs"
        variant="subtle"
        className="w-fit"
        disabled={fields.length >= 10}
        onClick={() => append({ upto_kwh: null, rate: 0 })}
      >
        Add slab
      </Button>
      <p className="text-[11px] text-mute">
        Telescopic: the first units are charged at the first rate, the next units at the next rate, and so on. Limits
        are per month.
      </p>
    </div>
  )
}

function TodEditor({ control, register }: Form) {
  const { fields, append, remove } = useFieldArray({ control, name: 'tod_windows' })
  return (
    <div className="flex flex-col gap-3">
      {fields.map((field, i) => (
        <div key={field.id} className="grid grid-cols-2 gap-2.5 rounded-[12px] bg-field/50 p-3 sm:grid-cols-[1.3fr_1fr_1fr_1fr_auto] sm:items-end">
          <Field label="Name" className="col-span-2 sm:col-span-1">
            {(id) => <Input id={id} {...register(`tod_windows.${i}.label`)} />}
          </Field>
          <Field label="From">{(id) => <Input id={id} type="time" step={1800} {...register(`tod_windows.${i}.start`)} />}</Field>
          <Field label="To">{(id) => <Input id={id} type="time" step={1800} {...register(`tod_windows.${i}.end`)} />}</Field>
          <Field label="Change" hint="− is a discount">
            {(id, d) => <Rupees id={id} d={d} {...register(`tod_windows.${i}.adjust_inr_per_kwh`)} />}
          </Field>
          <Button size="xs" variant="subtle" onClick={() => remove(i)} aria-label={`Remove ${field.label}`}>
            Remove
          </Button>
        </div>
      ))}
      <Button
        size="xs"
        variant="subtle"
        className="w-fit"
        disabled={fields.length >= 8}
        onClick={() => append({ label: 'Window', start: '18:00', end: '22:00', adjust_inr_per_kwh: 0 })}
      >
        Add window
      </Button>
      <p className="text-[11px] text-mute">
        Most Indian ToD tariffs discount solar hours and add a surcharge in the evening peak. Hours outside your windows
        use the normal rate.
      </p>
    </div>
  )
}

export default function TariffSettings() {
  const { data: summary } = useOnboardingSummary()
  const { saveGrid } = useOnboardingMutations()
  const presets = useTariffPresets()
  const queryClient = useQueryClient()
  const form = useForm<TariffFormInput, unknown, TariffFormValues>({ resolver: zodResolver(tariffSchema) })
  const grid = summary?.grid
  const { register, control, handleSubmit, formState, reset, getValues, setError } = form
  const values = useWatch({ control }) as TariffFormValues

  useEffect(() => {
    if (grid) reset(formFromGrid(grid))
  }, [grid, reset])

  if (summary && !grid)
    return <EmptyState title="Off-grid home" body="Tariff settings apply to homes connected to the grid." />
  if (!grid) return <Spinner />

  const errors = formState.errors
  const problems = values?.slabs ? tariffProblems(values) : []
  const warnings = values?.slabs ? tariffWarnings(values) : []
  const preset = presets.data?.find((p) => p.id === values?.preset)

  const submit = handleSubmit((parsed) => {
    const blocking = tariffProblems(parsed)
    if (blocking.length) return setError('root', { message: blocking[0] })
    saveGrid.mutate(gridBodyFromForm(parsed, grid.tariff_type), {
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: billingKeys.all })
        void queryClient.invalidateQueries({ queryKey: ['energy'] })
      },
    })
  })

  return (
    <form noValidate onSubmit={submit} className="grid gap-[14px] xl:grid-cols-[1fr_340px]">
      <div className="flex flex-col gap-[14px]">
        <Card title="Start from your DISCOM">
          <Field
            label="Preset"
            hint={
              preset
                ? `${preset.source}`
                : 'Pick your electricity company to fill in typical rates, then match them to your latest bill.'
            }
          >
            {(id, d) => (
              <Select
                id={id}
                aria-describedby={d}
                value={values?.preset ?? ''}
                onChange={(event) => {
                  const picked = presets.data?.find((p) => p.id === event.target.value)
                  if (picked) reset(formFromPreset(picked, getValues() as TariffFormValues), { keepDefaultValues: true })
                  else form.setValue('preset', '', { shouldDirty: true })
                }}
              >
                <option value="">My own rates</option>
                {presets.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label} (illustrative)
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </Card>

        <Card title="Energy charge">
          <div className="flex flex-col gap-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-[13px] text-ink">Slab (telescopic) rates</p>
                <p className="text-[11px] text-mute">Off means one flat rate for every unit.</p>
              </div>
              <Controller
                control={control}
                name="use_slabs"
                render={({ field }) => (
                  <Toggle checked={Boolean(field.value)} onChange={field.onChange} label="Use slab rates" />
                )}
              />
            </div>
            {values?.use_slabs ? (
              <SlabEditor control={control} register={register} />
            ) : (
              <Field label="Energy charge" error={errors.energy_charge_inr_per_kwh?.message}>
                {(id, d) => <Rupees id={id} d={d} {...register('energy_charge_inr_per_kwh')} />}
              </Field>
            )}
          </div>
        </Card>

        <Card title="Other charges on your bill">
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Fixed charge" error={errors.fixed_charge_inr?.message}>
              {(id, d) => (
                <Rupees
                  id={id}
                  d={d}
                  suffix={values?.fixed_charge_basis === 'per_kw_month' ? '/kW/month' : '/month'}
                  {...register('fixed_charge_inr')}
                />
              )}
            </Field>
            <Field label="Fixed charge is">
              {(id) => (
                <Select id={id} {...register('fixed_charge_basis')}>
                  <option value="per_month">a flat amount a month</option>
                  <option value="per_kw_month">per kW of sanctioned load</option>
                </Select>
              )}
            </Field>
            <Field label="Electricity duty" error={errors.electricity_duty_pct?.message}>
              {(id, d) => (
                <InputAdornment suffix="%">
                  <Input id={id} type="number" step="0.01" aria-describedby={d} {...register('electricity_duty_pct')} />
                </InputAdornment>
              )}
            </Field>
            <Field label="Duty is charged on">
              {(id) => (
                <Select id={id} {...register('duty_on')}>
                  <option value="energy">the energy charge</option>
                  <option value="energy_fixed_fac">energy, fixed and fuel charges</option>
                </Select>
              )}
            </Field>
            <Field label="Fuel adjustment (FAC)" error={errors.fac_inr_per_kwh?.message}>
              {(id, d) => <Rupees id={id} d={d} {...register('fac_inr_per_kwh')} />}
            </Field>
            <Field label="Sanctioned load" error={errors.sanctioned_load_kw?.message} hint="0.5 to 100 kW, as on your bill">
              {(id, d) => (
                <InputAdornment suffix="kW">
                  <Input id={id} type="number" step="0.5" aria-describedby={d} {...register('sanctioned_load_kw')} />
                </InputAdornment>
              )}
            </Field>
            <Field label="DISCOM">{(id) => <Input id={id} placeholder="MSEDCL" {...register('discom')} />}</Field>
            <Field label="Billing cycle">
              {() => (
                <Controller
                  control={control}
                  name="billing_cycle"
                  render={({ field }) => (
                    <Segmented
                      label="Billing cycle"
                      value={field.value}
                      onChange={field.onChange}
                      options={[
                        { value: 'monthly', label: 'Monthly' },
                        { value: 'bimonthly', label: 'Every two months' },
                      ]}
                    />
                  )}
                />
              )}
            </Field>
          </div>
        </Card>

        <Card title="Time-of-day rates">
          <div className="flex flex-col gap-5">
            <div className="flex items-center justify-between gap-3">
              <p className="text-[13px] text-ink">My tariff has time-of-day windows</p>
              <Controller
                control={control}
                name="use_tod"
                render={({ field }) => (
                  <Toggle checked={Boolean(field.value)} onChange={field.onChange} label="Use time-of-day rates" />
                )}
              />
            </div>
            {values?.use_tod && <TodEditor control={control} register={register} />}
          </div>
        </Card>
      </div>

      <div className="flex flex-col gap-[14px]">
        <Card title="Solar exports">
          <div className="flex flex-col gap-5">
            <Controller
              control={control}
              name="settlement_mode"
              render={({ field }) => (
                <ChoiceCards
                  name="How exports are settled"
                  columns="grid-cols-1"
                  value={field.value}
                  onChange={field.onChange}
                  options={SETTLEMENT_MODES.map((v) => ({ value: v, ...SETTLEMENT_LABELS[v] }))}
                />
              )}
            />
            {(values?.settlement_mode === 'net_billing' || values?.settlement_mode === 'gross_metering') && (
              <Field label="Export rate" error={errors.export_credit_inr_per_kwh?.message}>
                {(id, d) => <Rupees id={id} d={d} {...register('export_credit_inr_per_kwh')} />}
              </Field>
            )}
            {values?.settlement_mode === 'net_metering' && (
              <Field
                label="Year-end surplus rate"
                error={errors.surplus_settlement_inr_per_kwh?.message}
                hint="Units still banked at the end of the year are usually paid at about ₹2.5 to ₹3.5. Blank uses ₹3."
              >
                {(id, d) => <Rupees id={id} d={d} {...register('surplus_settlement_inr_per_kwh')} />}
              </Field>
            )}
          </div>
        </Card>
        {[...problems, ...(errors.root?.message ? [errors.root.message] : [])].map((p) => (
          <p key={p} role="alert" className="text-[12px] text-danger-ink">
            {p}
          </p>
        ))}
        {warnings.map((w) => (
          <p key={w} className="text-[12px] text-accent-ink">
            {w}
          </p>
        ))}
        {saveGrid.isError && (
          <p role="alert" className="text-[12px] text-danger-ink">
            {errorMessage(saveGrid.error)}
          </p>
        )}
        {saveGrid.isSuccess && !formState.isDirty && (
          <p role="status" className="text-[12px] text-success-ink">
            Tariff saved. Savings, bill checks and the what-if now use these rates.
          </p>
        )}
        <Button
          type="submit"
          disabled={saveGrid.isPending || !formState.isDirty || problems.length > 0}
          icon={saveGrid.isPending ? <Spinner /> : undefined}
        >
          Save tariff
        </Button>
        <p className="text-[11px] text-mute">
          Presets are illustrative. Check every rate against your latest bill or your DISCOM&apos;s tariff order.
        </p>
      </div>
    </form>
  )
}
