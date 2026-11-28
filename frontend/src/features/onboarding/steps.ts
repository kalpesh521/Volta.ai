import type { OnboardingStatus, SystemType } from '@/api/endpoints/onboarding'

export type WizardStep = 'panels' | 'inverter' | 'battery' | 'grid' | 'appliances' | 'review'

export const WIZARD_STEPS: readonly { key: WizardStep; label: string }[] = [
  { key: 'panels', label: 'Solar panels' },
  { key: 'inverter', label: 'Inverter' },
  { key: 'battery', label: 'Battery' },
  { key: 'grid', label: 'Grid' },
  { key: 'appliances', label: 'Appliances' },
  { key: 'review', label: 'Review' },
]

export const needsBattery = (systemType: SystemType | null | undefined) => systemType !== 'On-grid'
export const needsGrid = (systemType: SystemType | null | undefined) => systemType !== 'Off-grid'

export function isStepSkipped(step: WizardStep, systemType: SystemType | null | undefined) {
  if (step === 'battery') return !needsBattery(systemType)
  if (step === 'grid') return !needsGrid(systemType)
  return false
}

export function activeSteps(systemType: SystemType | null | undefined) {
  return WIZARD_STEPS.filter((step) => !isStepSkipped(step.key, systemType)).map((step) => step.key)
}

export function adjacentStep(
  current: WizardStep,
  systemType: SystemType | null | undefined,
  direction: 1 | -1,
) {
  const steps = activeSteps(systemType)
  const index = steps.indexOf(current)
  return steps[Math.min(steps.length - 1, Math.max(0, index + direction))]!
}

export function resumeStep(status: OnboardingStatus | undefined): WizardStep {
  if (!status || !status.steps_completed.includes('system')) return 'panels'
  const remaining = status.steps_remaining
  if (remaining.includes('battery')) return 'battery'
  if (remaining.includes('grid')) return 'grid'
  if (remaining.includes('appliances')) return 'appliances'
  return 'review'
}

export const skipReason = (step: WizardStep, systemType: SystemType | null | undefined) =>
  isStepSkipped(step, systemType) ? `Not needed for ${systemType}` : null
