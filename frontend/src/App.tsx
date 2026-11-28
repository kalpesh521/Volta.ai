import { lazy, Suspense } from 'react'
import { RouterProvider } from 'react-router'
import { router } from '@/app/router'
import { SessionGate } from '@/features/auth/guards'
import { SessionProvider } from '@/features/auth/SessionContext'
import { useApplyTheme } from '@/hooks/useTheme'

const QueryDevtools = import.meta.env.DEV
  ? lazy(() => import('@tanstack/react-query-devtools').then((m) => ({ default: m.ReactQueryDevtools })))
  : null

type AppProps = { session: { signOut: () => Promise<void> } }

export default function App({ session }: AppProps) {
  useApplyTheme()
  return (
    <SessionProvider value={session}>
      <SessionGate>
        <RouterProvider router={router} />
      </SessionGate>
      {QueryDevtools && (
        <Suspense fallback={null}>
          <QueryDevtools buttonPosition="bottom-left" />
        </Suspense>
      )}
    </SessionProvider>
  )
}
