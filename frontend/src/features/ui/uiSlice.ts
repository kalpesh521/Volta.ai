import { createSlice, type PayloadAction } from '@reduxjs/toolkit'

type UiState = { suryaaDrawerOpen: boolean; mobileMoreOpen: boolean; killSwitchStopped: boolean }

const uiSlice = createSlice({
  name: 'ui',
  initialState: { suryaaDrawerOpen: false, mobileMoreOpen: false, killSwitchStopped: false } as UiState,
  reducers: {
    suryaaDrawerToggled: (state, action: PayloadAction<boolean | undefined>) => {
      state.suryaaDrawerOpen = action.payload ?? !state.suryaaDrawerOpen
    },
    mobileMoreToggled: (state, action: PayloadAction<boolean | undefined>) => {
      state.mobileMoreOpen = action.payload ?? !state.mobileMoreOpen
    },
    killSwitchChanged: (state, action: PayloadAction<boolean>) => {
      state.killSwitchStopped = action.payload
    },
  },
  selectors: {
    selectSuryaaDrawerOpen: (state) => state.suryaaDrawerOpen,
    selectMobileMoreOpen: (state) => state.mobileMoreOpen,
    selectKillSwitchStopped: (state) => state.killSwitchStopped,
  },
})

export const { suryaaDrawerToggled, mobileMoreToggled, killSwitchChanged } = uiSlice.actions
export const { selectSuryaaDrawerOpen, selectMobileMoreOpen, selectKillSwitchStopped } = uiSlice.selectors
export default uiSlice
