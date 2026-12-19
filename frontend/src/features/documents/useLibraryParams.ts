import { useCallback } from 'react'
import { useSearchParams } from 'react-router'
import { LIBRARY_PARAMS, parseLibraryParams, withParam, type FileFilter } from './library'

/**
 * The page's URL state: the file filter (`?type=`) and the bill picked for the Bill check (`?bill=`).
 * Both replace the history entry, so the Back button leaves the page instead of stepping through filters.
 */
export function useLibraryParams() {
  const [params, setParams] = useSearchParams()
  const { filter, billId } = parseLibraryParams(params)

  const update = useCallback(
    (key: string, value: string | null) =>
      setParams((current) => withParam(current, key, value), { replace: true, preventScrollReset: true }),
    [setParams],
  )
  const setFilter = useCallback((next: FileFilter) => update(LIBRARY_PARAMS.filter, next), [update])
  const setBillId = useCallback((next: string | null) => update(LIBRARY_PARAMS.bill, next), [update])

  return { filter, billId, setFilter, setBillId }
}
