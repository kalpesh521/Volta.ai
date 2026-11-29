import { createSlice, type PayloadAction } from '@reduxjs/toolkit'
import { sessionEnded } from '@/features/auth/authSlice'

type HouseholdState = {
  activeId: string | null
  /** Short status line announced after the user switches homes ("Now viewing Pune"). */
  notice: { id: number; text: string } | null
}

const initialState: HouseholdState = { activeId: null, notice: null }

const householdSlice = createSlice({
  name: 'household',
  initialState,
  reducers: {
    householdSelected: (state, action: PayloadAction<string | null>) => {
      state.activeId = action.payload
    },
    householdNoticeShown: (state, action: PayloadAction<string>) => {
      state.notice = { id: (state.notice?.id ?? 0) + 1, text: action.payload }
    },
    householdNoticeCleared: (state, action: PayloadAction<number>) => {
      if (state.notice?.id === action.payload) state.notice = null
    },
  },
  extraReducers: (builder) => builder.addCase(sessionEnded, () => initialState),
  selectors: {
    selectActiveHousehold: (state) => state.activeId,
    selectHouseholdNotice: (state) => state.notice,
  },
})

export const { householdSelected, householdNoticeShown, householdNoticeCleared } = householdSlice.actions
export const { selectActiveHousehold, selectHouseholdNotice } = householdSlice.selectors
export default householdSlice
