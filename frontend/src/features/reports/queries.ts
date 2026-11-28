import { useQuery } from '@tanstack/react-query'
import { reportsApi, type ReportSummary } from '@/api/endpoints/reports'
import { qk } from '@/api/queryKeys'

export function useReports(kind?: ReportSummary['kind']) {
  return useQuery({
    queryKey: qk.reports(kind),
    queryFn: () => reportsApi.list(kind),
    select: (data) => data.items,
  })
}

export function useReport(id: string | null) {
  return useQuery({ queryKey: qk.report(id ?? ''), queryFn: () => reportsApi.detail(id!), enabled: !!id })
}
