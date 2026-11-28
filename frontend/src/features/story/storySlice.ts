import { createSlice, type PayloadAction } from '@reduxjs/toolkit'

type StoryState = { activeStop: number }

const initialState: StoryState = { activeStop: 0 }

const storySlice = createSlice({
  name: 'story',
  initialState,
  reducers: {
    activeStopChanged: (state, action: PayloadAction<number>) => {
      state.activeStop = action.payload
    },
  },
  selectors: {
    selectActiveStop: (state) => state.activeStop,
  },
})

export const { activeStopChanged } = storySlice.actions
export const { selectActiveStop } = storySlice.selectors
export default storySlice
