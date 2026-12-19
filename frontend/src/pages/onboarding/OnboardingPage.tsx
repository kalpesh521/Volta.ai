import { zodResolver } from '@hookform/resolvers/zod'
import { useEffect, useRef, useState } from 'react'
import { FormProvider, useForm, useWatch } from 'react-hook-form'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router'
import type { OnboardingSummary } from '@/api/endpoints/onboarding'
import { errorMessage } from '@/api/errors'
import { BrandMark } from '@/components/app/Brand'
import { DocumentTitle } from '@/components/app/DocumentTitle'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { useSession } from '@/features/auth/sessionContext'
import { Splash } from '@/features/auth/guards'
import { ADD_HOME_PATH, fallbackCompleteHome, homeLabel } from '@/features/household/activeHome'
import { HomeSwitcher } from '@/features/household/HomeSwitcher'
import { useHousehold } from '@/features/household/useHousehold'
import { useSelectHome } from '@/features/household/useSelectHome'
import {
  useHomeMutations,
  useHomes,
  useOnboardingMutations,
  useOnboardingStatus,
  useOnboardingSummary,
} from '@/features/onboarding/queries'
import {
  activeSteps,
  adjacentStep,
  isStepSkipped,
  resumeStep,
  skipReason,
  WIZARD_STEPS,
  type WizardStep,
} from '@/features/onboarding/steps'
import {
  STEP_FIELDS,
  WIZARD_DEFAULTS,
  wizardSchema,
  type WizardValues,
} from '@/features/onboarding/wizardSchema'
import { cn } from '@/lib/cn'
import { CONNECTION_PATH } from '@/features/connection/view'
import { OnboardingPreview } from './OnboardingPreview'
import { AppliancesStep } from './steps/AppliancesStep'
import { BatteryStep } from './steps/BatteryStep'
import { GridStep } from './steps/GridStep'
import { InverterStep } from './steps/InverterStep'
import { PanelsStep } from './steps/PanelsStep'
import { ReviewStep } from './steps/ReviewStep'

const STEP_TITLES: Record<WizardStep, string> = {
  panels: 'Tell us about your solar panels',
  inverter: 'Your inverter',
  battery: 'Battery & backup',
  grid: 'Grid & tariff',
  appliances: 'Your appliances',
  review: 'Review & finish',
}

const isStep = (value: string | undefined): value is WizardStep =>
  WIZARD_STEPS.some((step) => step.key === value)

function fromSummary(summary: OnboardingSummary): WizardValues {
  const { system, battery, grid, appliances } = summary
  return {
    ...WIZARD_DEFAULTS,
    panel_type: system.panel_type,
    panel_qty: system.panel_qty,
    system_type: system.system_type,
    location: system.location ?? '',
    // The API sends Decimal fields as strings ("3200.00"); the form works in numbers.
    avg_monthly_bill: system.avg_monthly_bill == null ? undefined : Number(system.avg_monthly_bill),
    inverter_brand: system.inverter_brand,
    inverter_capacity_kw: Number(system.inverter_capacity_kw),
    primary_goal: system.primary_goal,
    ...(battery ? { ...battery, battery_capacity_kwh: Number(battery.battery_capacity_kwh) } : {}),
    ...(grid
      ? {
          meter_type: grid.meter_type,
          sanctioned_load_kw: Number(grid.sanctioned_load_kw),
          tariff_type: grid.tariff_type,
          discom: grid.discom ?? '',
        }
      : {}),
    appliances: appliances.length ? appliances : WIZARD_DEFAULTS.appliances,
  }
}

/** Steps that run before a new home exists on the server (it is created on the inverter step). */
const PRE_CREATE_STEPS: readonly WizardStep[] = ['panels', 'inverter']

/**
 * `?new=1` adds another home: the form starts blank and the inverter step creates the home
 * (POST /onboarding/homes), selects it, and continues the wizard scoped to it. Otherwise the
 * wizard edits/continues the active home — every call carries its household_id.
 * The wizard remounts per home so a switch never shows another home's values.
 */
export default function OnboardingPage() {
  const householdId = useHousehold()
  const [params] = useSearchParams()
  const adding = params.get('new') === '1'
  // A brand-new account's first home gets its id mid-wizard (null → id); keep that instance mounted.
  const [seenId, setSeenId] = useState(householdId)
  const [firstHomeId, setFirstHomeId] = useState<string | null>(null)
  if (seenId !== householdId) {
    setSeenId(householdId)
    if (seenId === null && !adding) setFirstHomeId(householdId)
  }
  const key = adding
    ? 'new-home'
    : householdId === null || householdId === firstHomeId
      ? 'first-home'
      : householdId
  return <OnboardingWizard key={key} adding={adding} />
}

function OnboardingWizard({ adding }: { adding: boolean }) {
  const { step: param } = useParams()
  const navigate = useNavigate()
  const { signOut } = useSession()
  const householdId = useHousehold()
  const selectHome = useSelectHome()
  const { data: homeList } = useHomes()
  const homes = homeList?.homes ?? []
  const status = useOnboardingStatus(!adding)
  const hasSystem = !adding && !!status.data?.steps_completed.includes('system')
  const summary = useOnboardingSummary(hasSystem)
  const mutations = useOnboardingMutations()
  const { createHome } = useHomeMutations()
  const [submitError, setSubmitError] = useState<string | null>(null)
  const hydrated = useRef(false)
  // Where "Start monitoring" lands: the dashboard, or the inverter connection page when the owner asked for it.
  const afterSetup = useRef('/app')

  const form = useForm<WizardValues>({
    resolver: zodResolver(wizardSchema),
    defaultValues: WIZARD_DEFAULTS,
    mode: 'onTouched',
  })
  const systemType = useWatch({ control: form.control, name: 'system_type' })

  useEffect(() => {
    // `summary.data` can come from the query cache even while the query is disabled (e.g. the previous
    // home's summary when adding another home), so only hydrate when this wizard edits a saved home.
    if (hydrated.current || !hasSystem || !summary.data) return
    hydrated.current = true
    form.reset(fromSummary(summary.data))
  }, [hasSystem, summary.data, form])

  if (!adding && (status.isPending || (hasSystem && summary.isPending)))
    return <Splash label="Loading your setup" />
  const editing = !adding && !!status.data?.is_complete
  if (editing && !param) return <Navigate to="/app" replace />
  if (adding && !(isStep(param) && PRE_CREATE_STEPS.includes(param)))
    return <Navigate to={ADD_HOME_PATH} replace />
  if (!isStep(param)) return <Navigate to={`/onboarding/${resumeStep(status.data)}`} replace />

  const step = param
  if (isStepSkipped(step, systemType))
    return <Navigate to={`/onboarding/${adjacentStep(step, systemType, 1)}`} replace />

  const steps = activeSteps(systemType)
  const position = steps.indexOf(step) + 1
  const go = (target: WizardStep) =>
    navigate(`/onboarding/${target}${adding && PRE_CREATE_STEPS.includes(target) ? '?new=1' : ''}`)
  const busy = createHome.isPending || Object.values(mutations).some((mutation) => mutation.isPending)
  // Copy for a second+ home being set up (not when re-editing an existing home).
  const isNextHome = adding || (!editing && homes.some((home) => home.household_id !== householdId))
  const backTo =
    adding || !status.data?.is_complete ? fallbackCompleteHome(homeList, adding ? null : householdId) : null

  const save = async (values: WizardValues) => {
    if (step === 'inverter') {
      const system = {
        panel_type: values.panel_type,
        panel_qty: values.panel_qty,
        system_type: values.system_type,
        location: values.location || null,
        avg_monthly_bill: values.avg_monthly_bill ?? null,
        inverter_brand: values.inverter_brand,
        inverter_capacity_kw: values.inverter_capacity_kw,
        primary_goal: values.primary_goal,
      }
      if (adding) {
        // Resolves after the home list has refetched, so the new home is valid when selected.
        const created = await createHome.mutateAsync(system)
        selectHome(created.household_id)
        navigate(`/onboarding/${adjacentStep(step, values.system_type, 1)}`, { replace: true })
        return
      }
      await mutations.saveSystem.mutateAsync(system)
    }
    if (step === 'battery') {
      await mutations.saveBattery.mutateAsync({
        battery_capacity_kwh: values.battery_capacity_kwh,
        backup_hours: values.backup_hours,
        reserve_pct: values.reserve_pct,
      })
    }
    if (step === 'grid') {
      await mutations.saveGrid.mutateAsync({
        meter_type: values.meter_type,
        sanctioned_load_kw: values.sanctioned_load_kw,
        tariff_type: values.tariff_type,
        discom: values.discom || null,
      })
    }
    if (step === 'appliances') await mutations.saveAppliances.mutateAsync(values.appliances)
    if (step === 'review') {
      if (!editing) await mutations.complete.mutateAsync()
      navigate(afterSetup.current, { replace: true })
      return
    }
    go(adjacentStep(step, values.system_type, 1))
  }

  const onContinue = async () => {
    setSubmitError(null)
    const valid = await form.trigger(STEP_FIELDS[step])
    if (!valid) return
    try {
      await save(form.getValues())
    } catch (error) {
      setSubmitError(errorMessage(error, 'We couldn’t save this step. Please try again.'))
    }
  }

  const StepBody = {
    panels: PanelsStep,
    inverter: InverterStep,
    battery: BatteryStep,
    grid: GridStep,
    appliances: AppliancesStep,
  }

  return (
    <FormProvider {...form}>
      <div className="min-h-dvh bg-bg bg-[radial-gradient(circle_at_78%_42%,rgba(255,106,19,0.14),transparent_38%)]">
        <DocumentTitle page={`${STEP_TITLES[step]} · Setup`} />
        <header className="flex items-center justify-between px-5 pt-6 sm:px-[42px] sm:pt-8">
          <Link to="/" aria-label="Volta home">
            <BrandMark />
          </Link>
          <div className="flex items-center gap-2 sm:gap-3">
            {backTo && (
              <button
                type="button"
                onClick={() => {
                  selectHome(backTo.household_id)
                  navigate('/app')
                }}
                className={cn(
                  'min-h-11 items-center truncate px-2 text-[12px] text-ink-2 hover:text-ink',
                  // On phones the switcher (when shown) already offers the way back.
                  homes.length > 1 && !adding ? 'hidden sm:inline-flex' : 'inline-flex',
                )}
              >
                ← Back to {homeLabel(backTo, homes)}
              </button>
            )}
            {homes.length > 1 && !adding && <HomeSwitcher />}
            {!backTo && (
              <button
                type="button"
                onClick={() => void signOut()}
                className="min-h-11 px-2 text-[12px] text-ink-2 hover:text-ink"
              >
                Save & exit
              </button>
            )}
          </div>
        </header>
        <main className="mx-auto grid max-w-[1210px] gap-10 px-4 py-8 sm:px-8 lg:grid-cols-[minmax(0,756px)_1fr] lg:gap-[34px] lg:py-12">
          <div className="min-w-0">
            <p className="text-[10px] font-medium tracking-[0.18em] text-eyebrow uppercase">
              {isNextHome ? 'Add another home' : 'Set up your sun in 3 minutes'}
            </p>
            <h1 className="mt-2 font-display text-[30px] leading-[1.08] font-semibold tracking-[-0.035em] text-ink sm:text-[38px]">
              {isNextHome ? 'Let’s set up' : 'Let’s get to know'}
              <br />
              {isNextHome ? 'your next home.' : 'your solar home.'}
            </h1>
            <p className="mt-2 text-[13px] text-ink-2">
              A few details help Volta monitor your system and deliver accurate insights.
            </p>

            <ol className="mt-6 flex gap-2 overflow-x-auto pb-1 scrollbar-none" aria-label="Setup progress">
              {WIZARD_STEPS.map((item) => {
                const skipped = isStepSkipped(item.key, systemType)
                const current = item.key === step
                // Number only the steps this home goes through, so the pills agree with "Step n of m".
                const number = steps.indexOf(item.key) + 1
                return (
                  <li key={item.key} className="shrink-0">
                    <span
                      title={skipReason(item.key, systemType) ?? undefined}
                      aria-current={current ? 'step' : undefined}
                      className={cn(
                        'inline-flex h-8 items-center rounded-full border px-3 text-[11px] whitespace-nowrap',
                        current
                          ? 'border-volta/70 bg-volta/10 text-accent-ink'
                          : skipped
                            ? 'border-line text-mute line-through opacity-50'
                            : 'border-line-strong text-ink-2',
                      )}
                    >
                      {skipped ? item.label : `${number} · ${item.label}`}
                      {skipped && <span className="sr-only"> (skipped)</span>}
                    </span>
                  </li>
                )
              })}
            </ol>

            <section className="mt-6 rounded-[22px] border border-line bg-[rgba(22,23,26,0.94)] p-5 shadow-card sm:p-[30px] [[data-theme=light]_&]:bg-white">
              <header className="mb-6 flex items-center justify-between gap-3">
                <h2 className="text-[15px] font-semibold text-ink">{STEP_TITLES[step]}</h2>
                <span className="rounded-full border border-line-strong px-2.5 py-1 text-[11px] font-semibold text-ink">
                  Step {position} of {steps.length}
                </span>
              </header>
              <form
                noValidate
                onSubmit={(event) => {
                  event.preventDefault()
                  afterSetup.current = '/app'
                  void onContinue()
                }}
              >
                {step === 'review' ? (
                  <>
                    <ReviewStep onEdit={go} />
                    <ConnectInverterCta
                      disabled={busy}
                      onConnectNow={() => {
                        afterSetup.current = CONNECTION_PATH
                        void onContinue()
                      }}
                    />
                  </>
                ) : (
                  (() => {
                    const Body = StepBody[step]
                    return <Body />
                  })()
                )}
                {submitError && (
                  <p
                    role="alert"
                    className="mt-5 rounded-[10px] border border-danger/40 bg-danger/10 px-3.5 py-2.5 text-[13px] text-danger-ink"
                  >
                    {submitError}
                  </p>
                )}
                <footer className="mt-8 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
                  {position > 1 ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => go(adjacentStep(step, systemType, -1))}
                    >
                      ← Back
                    </Button>
                  ) : (
                    <p className="text-[11px] text-mute">You can edit these details any time.</p>
                  )}
                  <Button
                    type="submit"
                    size="sm"
                    className="rounded-[10px]"
                    disabled={busy}
                    icon={busy ? <Spinner /> : <span aria-hidden>→</span>}
                  >
                    {step === 'review' ? (editing ? 'Save changes' : 'Start monitoring') : 'Continue'}
                  </Button>
                </footer>
              </form>
            </section>
          </div>
          <OnboardingPreview />
        </main>
      </div>
    </FormProvider>
  )
}

/** Optional last step: connect the real inverter now (after saving the setup) or later from Settings. */
function ConnectInverterCta({ onConnectNow, disabled }: { onConnectNow: () => void; disabled: boolean }) {
  return (
    <div className="mt-4 flex flex-col gap-3 rounded-[12px] border border-line p-4 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="text-[13px] font-semibold text-ink">Connect your inverter now or later</p>
        <p className="mt-1 text-[12px] text-ink-2">
          Until you do, Volta shows demo data. You can connect it any time in Settings → Solar system
          connection.
        </p>
      </div>
      <Button
        type="button"
        size="xs"
        variant="subtle"
        className="shrink-0"
        disabled={disabled}
        onClick={onConnectNow}
      >
        Save &amp; connect inverter
      </Button>
    </div>
  )
}
