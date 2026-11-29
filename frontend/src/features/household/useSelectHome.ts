import { useCallback } from 'react'
import { useStore } from 'react-redux'
import { useAppDispatch } from '@/app/hooks'
import type { RootState } from '@/app/store'
import { newConversation } from '@/features/suryaa/suryaaSlice'
import { writeStorage } from '@/lib/storage'
import { activeHomeStorageKey } from './activeHome'
import { householdNoticeShown, householdSelected } from './householdSlice'

/**
 * Switch the active home: updates Redux (every household-scoped query and the live socket
 * follow it), remembers the choice for this user, and starts a fresh Suryaa thread so answers
 * about one home never sit under another.
 */
export function useSelectHome() {
  const dispatch = useAppDispatch()
  const store = useStore<RootState>()
  return useCallback(
    (householdId: string, options: { announce?: string } = {}) => {
      const state = store.getState()
      const previous = state.household.activeId
      const userId = state.auth.user?.id
      if (userId) writeStorage(activeHomeStorageKey(userId), householdId)
      if (previous === householdId) return
      if (previous !== null) dispatch(newConversation())
      dispatch(householdSelected(householdId))
      if (options.announce) dispatch(householdNoticeShown(options.announce))
    },
    [dispatch, store],
  )
}
