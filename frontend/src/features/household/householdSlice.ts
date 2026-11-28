import { createSlice, type PayloadAction } from '@reduxjs/toolkit'
import { sessionEnded } from '@/features/auth/authSlice'

type HouseholdState = { activeId: string | null }

const householdSlice = createSlice({
  name: 'household',
  initialState: { activeId: null } as HouseholdState,
  reducers: {
    householdSelected: (state, action: PayloadAction<string | null>) => {
      state.activeId = action.payload
    },
  },
  extraReducers: (builder) => builder.addCase(sessionEnded, () => ({ activeId: null })),
  selectors: { selectActiveHousehold: (state) => state.activeId },
})

export const { householdSelected } = householdSlice.actions
export const { selectActiveHousehold } = householdSlice.selectors
export default householdSlice
