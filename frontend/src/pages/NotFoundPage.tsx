import { Link } from 'react-router'
import { useAppSelector } from '@/app/hooks'
import { SuryaaOrb } from '@/components/app/Brand'
import { DocumentTitle } from '@/components/app/DocumentTitle'
import { selectAuthStatus } from '@/features/auth/authSlice'

/**
 * Shown for unknown URLs, both public and inside /app. Signed-in people go back to their dashboard;
 * visitors go to the home page (sending them to /app would only bounce them to the sign-in form).
 */
export default function NotFoundPage() {
  const signedIn = useAppSelector(selectAuthStatus) === 'authenticated'
  return (
    <div className="grid min-h-[60dvh] place-items-center px-6 py-16 text-center">
      <DocumentTitle page="Page not found" />
      <div className="flex flex-col items-center gap-4">
        <SuryaaOrb size={48} />
        <p className="font-mono text-[12px] tracking-[0.16em] text-mute uppercase">Error 404</p>
        <h1 className="font-display text-[26px] font-semibold text-ink">This page didn’t catch the sun.</h1>
        <p className="text-[13px] text-ink-2">The link may be old or mistyped.</p>
        <div className="flex flex-wrap items-center justify-center gap-3">
          <Link
            to={signedIn ? '/app' : '/'}
            className="inline-flex h-11 items-center rounded-[12px] bg-sunrise px-5 text-[14px] font-semibold text-obsidian"
          >
            {signedIn ? 'Go to dashboard' : 'Go to home page'}
          </Link>
          <Link
            to="/contact"
            className="inline-flex h-11 items-center rounded-[12px] border border-line-strong px-5 text-[14px] text-ink hover:border-ink-2"
          >
            Contact support
          </Link>
        </div>
      </div>
    </div>
  )
}
