import { isRouteErrorResponse, Link, useRouteError } from 'react-router'
import { BrandMark } from '@/components/app/Brand'
import { Button } from '@/components/ui/Button'

export function RouteError() {
  const error = useRouteError()
  const chunkFailed =
    error instanceof Error &&
    /dynamically imported module|Importing a module script failed/i.test(error.message)
  const title =
    isRouteErrorResponse(error) && error.status === 404 ? 'Page not found' : 'Something went wrong'
  return (
    <div className="grid min-h-dvh place-items-center bg-bg px-6 text-center">
      <div className="flex max-w-[420px] flex-col items-center gap-4">
        <BrandMark />
        <h1 className="font-display text-[26px] font-semibold text-ink">{title}</h1>
        <p className="text-[14px] text-ink-2">
          {chunkFailed
            ? 'A new version of Volta is available. Reload to continue.'
            : 'Please try again. If it keeps happening, contact support.'}
        </p>
        <div className="flex gap-3">
          <Button onClick={() => window.location.reload()}>Reload</Button>
          <Link
            to="/app"
            className="inline-flex h-11 items-center rounded-[14px] border border-line-strong px-5 text-sm text-ink"
          >
            Go to dashboard
          </Link>
        </div>
      </div>
    </div>
  )
}
