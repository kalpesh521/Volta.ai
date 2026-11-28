import { useEffect, type ReactNode } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { ErrorState } from '@/components/app/States'
import { ApiError } from '@/api/errors'
import { usePlatform } from '@/features/admin/queries'
import { useOnboardingStatus } from '@/features/onboarding/queries'
import { bootstrapSession, selectAuthStatus } from './authSlice'

export function Splash({ label = 'Loading Volta' }: { label?: string }) {
  return (
    <div role="status" aria-label={label} className="grid min-h-dvh place-items-center bg-bg">
      <div className="flex flex-col items-center gap-4">
        <SuryaaOrb size={56} thinking />
        <p className="font-display text-[15px] font-semibold tracking-[-0.02em] text-ink">Volta</p>
      </div>
    </div>
  )
}

export function SessionGate({ children }: { children: ReactNode }) {
  const dispatch = useAppDispatch()
  const status = useAppSelector(selectAuthStatus)
  useEffect(() => {
    if (status === 'unknown') void dispatch(bootstrapSession())
  }, [dispatch, status])
  return children
}

export function RequireAuth() {
  const status = useAppSelector(selectAuthStatus)
  const location = useLocation()
  if (status === 'unknown') return <Splash />
  if (status === 'anonymous')
    return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  return <Outlet />
}

export function RedirectIfAuthed() {
  const status = useAppSelector(selectAuthStatus)
  if (status === 'unknown') return <Splash />
  if (status === 'authenticated') return <Navigate to="/app" replace />
  return <Outlet />
}

export function RequireOnboarded() {
  const { data, isPending, isError, error, refetch } = useOnboardingStatus()
  if (isPending) return <Splash label="Loading your home" />
  if (isError)
    return (
      <ErrorState
        message={error instanceof ApiError ? error.message : 'Could not load your home.'}
        onRetry={() => void refetch()}
        className="min-h-dvh"
      />
    )
  if (!data.is_complete) return <Navigate to="/onboarding" replace />
  return <Outlet />
}

export function RequireAdmin() {
  const { isPending, isError } = usePlatform()
  if (isPending) return <Splash label="Checking access" />
  if (isError) return <Navigate to="/app" replace />
  return <Outlet />
}
