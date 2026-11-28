import { useCallback, useEffect } from 'react'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { preferenceChanged, selectThemePreference, type ResolvedTheme } from '@/features/theme/themeSlice'
import { useMediaQuery } from './useMediaQuery'

export function useResolvedTheme(): ResolvedTheme {
  const preference = useAppSelector(selectThemePreference)
  const systemLight = useMediaQuery('(prefers-color-scheme: light)')
  if (preference === 'system') return systemLight ? 'light' : 'dark'
  return preference
}

export function useApplyTheme() {
  const theme = useResolvedTheme()
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', theme === 'dark' ? '#0A0A0B' : '#F7F7F5')
  }, [theme])
}

export function useToggleTheme() {
  const theme = useResolvedTheme()
  const dispatch = useAppDispatch()
  return useCallback(
    () => dispatch(preferenceChanged(theme === 'dark' ? 'light' : 'dark')),
    [dispatch, theme],
  )
}
