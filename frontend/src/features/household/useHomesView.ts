import { useCallback } from 'react'
import { useLocation, useNavigate } from 'react-router'
import type { Home } from '@/api/endpoints/onboarding'
import { useHomes, useHomeSummaries } from '@/features/onboarding/queries'
import { homeLabel } from './activeHome'
import { useHousehold } from './useHousehold'
import { useSelectHome } from './useSelectHome'

/** Homes on the account plus the active one, with summaries cached per home. */
export function useHomesView(loadAllSummaries: boolean) {
  const { data, isPending } = useHomes()
  const activeId = useHousehold()
  const homes = data?.homes ?? []
  const summaries = useHomeSummaries(homes, (home) => loadAllSummaries || home.household_id === activeId)
  const summaryFor = (home: Home) => summaries[homes.indexOf(home)]?.data ?? null
  const active = homes.find((home) => home.household_id === activeId) ?? null
  return { list: data, homes, active, activeId, isPending, summaryFor }
}

/**
 * Pick-a-home flow shared by the switcher and settings: switching to a home that is not set up
 * continues its onboarding; switching to a set-up home from the wizard returns to the app.
 */
export function useSwitchHome() {
  const select = useSelectHome()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const activeId = useHousehold()
  return useCallback(
    (home: Home, homes: readonly Home[]) => {
      const onboarding = pathname.startsWith('/onboarding')
      if (!home.is_complete) {
        select(home.household_id)
        if (!onboarding || home.household_id !== activeId) navigate('/onboarding')
        return
      }
      select(home.household_id, { announce: `Now viewing ${homeLabel(home, homes)}` })
      if (onboarding) navigate('/app')
    },
    [activeId, navigate, pathname, select],
  )
}
