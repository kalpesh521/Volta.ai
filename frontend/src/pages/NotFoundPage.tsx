import { Link } from 'react-router'
import { SuryaaOrb } from '@/components/app/Brand'

export default function NotFoundPage() {
  return (
    <div className="grid min-h-[60dvh] place-items-center px-6 text-center">
      <div className="flex flex-col items-center gap-4">
        <SuryaaOrb size={48} />
        <h1 className="font-display text-[26px] font-semibold text-ink">This page didn’t catch the sun.</h1>
        <p className="text-[13px] text-ink-2">The link may be old or mistyped.</p>
        <Link
          to="/app"
          className="inline-flex h-11 items-center rounded-[12px] bg-sunrise px-5 text-[14px] font-semibold text-obsidian"
        >
          Go to dashboard
        </Link>
      </div>
    </div>
  )
}
