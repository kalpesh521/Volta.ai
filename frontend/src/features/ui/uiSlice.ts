import { createSlice, type PayloadAction } from '@reduxjs/toolkit'

// The automation kill switch is server state (features/automation/settingsQueries.ts), not UI state: it must survive a
// reload and actually stop the home's rules.
type UiState = { suryaaDrawerOpen: boolean; mobileMoreOpen: boolean }

const uiSlice = createSlice({
  name: 'ui',
  initialState: { suryaaDrawerOpen: false, mobileMoreOpen: false } as UiState,
  reducers: {
    suryaaDrawerToggled: (state, action: PayloadAction<boolean | undefined>) => {
      state.suryaaDrawerOpen = action.payload ?? !state.suryaaDrawerOpen
    },
    mobileMoreToggled: (state, action: PayloadAction<boolean | undefined>) => {
      state.mobileMoreOpen = action.payload ?? !state.mobileMoreOpen
    },
  },
  selectors: {
    selectSuryaaDrawerOpen: (state) => state.suryaaDrawerOpen,
    selectMobileMoreOpen: (state) => state.mobileMoreOpen,
  },
})

export const { suryaaDrawerToggled, mobileMoreToggled } = uiSlice.actions
export const { selectSuryaaDrawerOpen, selectMobileMoreOpen } = uiSlice.selectors
export default uiSlice
