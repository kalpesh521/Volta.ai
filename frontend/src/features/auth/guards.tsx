import { useEffect, useState, type ReactNode } from 'react'
import { Navigate, Outlet, useLocation, useSearchParams } from 'react-router'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { ErrorState } from '@/components/app/States'
import { ApiError } from '@/api/errors'
import { usePlatform } from '@/features/admin/queries'
import { adminAccessOnError } from '@/features/admin/view'
import { activeHomeStorageKey, resolveActiveHome } from '@/features/household/activeHome'
import { householdSelected } from '@/features/household/householdSlice'
import { useHousehold } from '@/features/household/useHousehold'
import { useHomes, useOnboardingStatus } from '@/features/onboarding/queries'
import { loginPathFor, safeNext } from '@/lib/navigation'
import { readStorage } from '@/lib/storage'
import { bootstrapSession, selectAuthStatus, selectUser } from './authSlice'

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

/**
 * Decides which home the signed-in app shows before anything household-scoped renders:
 * the user's last choice (localStorage) if that home still exists, else the primary.
 * If the home list cannot load, children render with no explicit home (the API then uses the primary).
 */
function HouseholdGate({ children }: { children: ReactNode }) {
  const dispatch = useAppDispatch()
  const user = useAppSelector(selectUser)
  const activeId = useHousehold()
  const homes = useHomes()
  const stored = activeId ?? (user ? readStorage(activeHomeStorageKey(user.id)) : null)
  const target = homes.data ? resolveActiveHome(homes.data, stored) : activeId
  const settled = target === activeId
  // Only the first resolution blocks with a splash; later ones (a first home just created in the
  // wizard, a home removed elsewhere) must not unmount the page mid-flow.
  const [ready, setReady] = useState(false)
  if (settled && !ready) setReady(true)

  useEffect(() => {
    if (!settled) dispatch(householdSelected(target))
  }, [dispatch, settled, target])

  if (homes.isPending || !ready) return <Splash label="Loading your homes" />
  return children
}

export function RequireAuth() {
  const status = useAppSelector(selectAuthStatus)
  const location = useLocation()
  if (status === 'unknown') return <Splash />
  if (status === 'anonymous')
    return <Navigate to={loginPathFor(location.pathname + location.search)} replace />
  return (
    <HouseholdGate>
      <Outlet />
    </HouseholdGate>
  )
}

/** Sign-in pages: a user who is already signed in goes straight to where they were heading (`?next=`). */
export function RedirectIfAuthed() {
  const status = useAppSelector(selectAuthStatus)
  const [params] = useSearchParams()
  if (status === 'unknown') return <Splash />
  if (status === 'authenticated') return <Navigate to={safeNext(params.get('next'))} replace />
  return <Outlet />
}

/**
 * Gates /app on the *active* home being set up. A user whose newly added home is incomplete is
 * sent to its wizard, which offers the home switcher and "Back to <home>" so they are never trapped.
 */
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

/**
 * Admin-only routes. Only a definite 401/403 from the platform check sends the user back to /app;
 * any other failure (network, 5xx) still renders the page, which shows its own degraded states.
 */
export function RequireAdmin() {
  const { isPending, isError, error } = usePlatform()
  if (isPending) return <Splash label="Checking access" />
  if (isError && adminAccessOnError(error) === 'redirect') return <Navigate to="/app" replace />
  return <Outlet />
}
