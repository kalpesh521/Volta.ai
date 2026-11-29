import { useEnergyProfile } from '@/features/energy/queries'
import { systemKind } from '@/features/energy/systemView'
import { suggestedPrompts } from './prompts'

/** The active home's system type, or null while its profile is loading / unknown. */
export function useSystemKind() {
  const { data: profile } = useEnergyProfile()
  return systemKind(profile)
}

export function useSuggestedPrompts(limit = 4) {
  return suggestedPrompts(useSystemKind(), limit)
}
