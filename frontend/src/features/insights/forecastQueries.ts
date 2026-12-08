import { useQuery } from '@tanstack/react-query'
import { insightsApi } from '@/api/endpoints/insights'
import { useHousehold } from '@/features/household/useHousehold'

export const forecastKey = (householdId: string | null, hours: number) =>
  ['insights', householdId, 'forecast', hours] as const

/** The active home's next-hours forecast, battery plan and best appliance times (recomputed at most every 15 min). */
export function useForecast(hours = 24) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: forecastKey(householdId, hours),
    queryFn: () => insightsApi.forecast(householdId, hours),
    staleTime: 15 * 60_000,
  })
}
