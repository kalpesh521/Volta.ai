import { createSlice, type PayloadAction } from '@reduxjs/toolkit'
import { readStorage } from '@/lib/storage'

export type ThemePreference = 'dark' | 'light' | 'system'
export type ResolvedTheme = 'dark' | 'light'

export const THEME_STORAGE_KEY = 'volta-theme'

const isPreference = (value: unknown): value is ThemePreference =>
  value === 'dark' || value === 'light' || value === 'system'

type ThemeState = { preference: ThemePreference }

export const loadThemeState = (): ThemeState => {
  const stored = readStorage(THEME_STORAGE_KEY)
  return { preference: isPreference(stored) ? stored : 'system' }
}

const themeSlice = createSlice({
  name: 'theme',
  initialState: loadThemeState,
  reducers: {
    preferenceChanged: (state, action: PayloadAction<ThemePreference>) => {
      state.preference = action.payload
    },
  },
  selectors: {
    selectThemePreference: (state) => state.preference,
  },
})

export const { preferenceChanged } = themeSlice.actions
export const { selectThemePreference } = themeSlice.selectors
export default themeSlice
