import { useQuery } from '@tanstack/react-query'
import { reportsApi, type ReportSummary } from '@/api/endpoints/reports'
import { useHousehold } from '@/features/household/useHousehold'

const reportsKey = (householdId: string | null, kind?: string) => ['reports', householdId, kind ?? 'all'] as const
const reportKey = (householdId: string | null, id: string) => ['reports', householdId, 'detail', id] as const

/** The active home's reports, newest period first. */
export function useReports(kind?: ReportSummary['kind']) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: reportsKey(householdId, kind),
    queryFn: () => reportsApi.list(kind, householdId),
    select: (data) => data.items,
  })
}

export function useReport(id: string | null) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: reportKey(householdId, id ?? ''),
    queryFn: () => reportsApi.detail(id!, householdId),
    enabled: !!id,
  })
}
