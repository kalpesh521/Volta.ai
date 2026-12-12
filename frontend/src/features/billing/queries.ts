import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { billingApi, type WhatIfIn } from '@/api/endpoints/billing'
import { useHousehold } from '@/features/household/useHousehold'

/** Keys for the billing screens. Every per-home key carries the home; saving the tariff invalidates `['billing']`. */
export const billingKeys = {
  all: ['billing'] as const,
  presets: ['billing', 'presets'] as const,
  whatIf: (h: string | null, input: WhatIfIn) => ['billing', h, 'what-if', input] as const,
  billCheck: (id: string) => ['billing', 'bill-check', id] as const,
  netMetering: (h: string | null) => ['billing', h, 'net-metering'] as const,
}

export function useTariffPresets() {
  return useQuery({ queryKey: billingKeys.presets, queryFn: billingApi.presets, staleTime: 60 * 60_000 })
}

/** Server-priced what-if for the active home; keeps the last result on screen while a new one loads. */
export function useWhatIf(input: WhatIfIn) {
  const householdId = useHousehold()
  return useQuery({
    queryKey: billingKeys.whatIf(householdId, input),
    queryFn: () => billingApi.whatIf(input, householdId),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  })
}

export function useBillCheck(documentId: string | undefined) {
  return useQuery({
    queryKey: billingKeys.billCheck(documentId ?? ''),
    queryFn: () => billingApi.billCheck(documentId as string),
    enabled: Boolean(documentId),
    retry: false,
  })
}

/** Banked units for the active home (net metering only; the server says when it does not apply). */
export function useNetMetering() {
  const householdId = useHousehold()
  return useQuery({
    queryKey: billingKeys.netMetering(householdId),
    queryFn: () => billingApi.netMetering(householdId),
    staleTime: 10 * 60_000,
    retry: false,
  })
}
