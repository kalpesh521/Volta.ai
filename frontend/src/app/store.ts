import { combineSlices, configureStore, createListenerMiddleware } from '@reduxjs/toolkit'
import authSlice from '@/features/auth/authSlice'
import householdSlice from '@/features/household/householdSlice'
import storySlice from '@/features/story/storySlice'
import suryaaSlice from '@/features/suryaa/suryaaSlice'
import themeSlice, { preferenceChanged, THEME_STORAGE_KEY } from '@/features/theme/themeSlice'
import uiSlice from '@/features/ui/uiSlice'
import { writeStorage } from '@/lib/storage'

const rootReducer = combineSlices(themeSlice, storySlice, authSlice, householdSlice, suryaaSlice, uiSlice)

const persistence = createListenerMiddleware()

persistence.startListening({
  actionCreator: preferenceChanged,
  effect: (action) => writeStorage(THEME_STORAGE_KEY, action.payload),
})

export const makeStore = (preloadedState?: Partial<RootState>) =>
  configureStore({
    reducer: rootReducer,
    preloadedState,
    middleware: (getDefault) => getDefault().prepend(persistence.middleware),
  })

export type RootState = ReturnType<typeof rootReducer>
export type AppStore = ReturnType<typeof makeStore>
export type AppDispatch = AppStore['dispatch']
