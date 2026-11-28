import { describe, expect, it } from 'vitest'
import type { OnboardingStatus } from '@/api/endpoints/onboarding'
import { activeSteps, adjacentStep, resumeStep, skipReason } from './steps'

const status = (
  completed: OnboardingStatus['steps_completed'],
  remaining: OnboardingStatus['steps_remaining'],
) => ({ steps_completed: completed, steps_remaining: remaining }) as OnboardingStatus

describe('onboarding steps', () => {
  it('skips battery for On-grid and grid for Off-grid', () => {
    expect(activeSteps('On-grid')).toEqual(['panels', 'inverter', 'grid', 'appliances', 'review'])
    expect(activeSteps('Off-grid')).toEqual(['panels', 'inverter', 'battery', 'appliances', 'review'])
    expect(activeSteps('Hybrid')).toHaveLength(6)
    expect(skipReason('battery', 'On-grid')).toBe('Not needed for On-grid')
  })

  it('moves to the next applicable step', () => {
    expect(adjacentStep('inverter', 'On-grid', 1)).toBe('grid')
    expect(adjacentStep('appliances', 'Off-grid', -1)).toBe('battery')
    expect(adjacentStep('panels', 'Hybrid', -1)).toBe('panels')
  })

  it('resumes where the server says work remains', () => {
    expect(resumeStep(undefined)).toBe('panels')
    expect(resumeStep(status([], ['system']))).toBe('panels')
    expect(resumeStep(status(['system'], ['battery', 'grid', 'appliances']))).toBe('battery')
    expect(resumeStep(status(['system', 'battery'], ['grid', 'appliances']))).toBe('grid')
    expect(resumeStep(status(['system', 'grid', 'appliances'], []))).toBe('review')
  })
})
