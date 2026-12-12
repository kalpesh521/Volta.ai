import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { BrandMark, SunCore } from '@/components/app/Brand'
import { DocumentTitle } from '@/components/app/DocumentTitle'
import { BatteryIcon, LockIcon, RupeeIcon, ShieldCheckIcon, SunIcon } from '@/components/ui/icons'
import { authContent, type AuthAsideCopy, type AuthCopy } from '@/content/auth'
import { cn } from '@/lib/cn'

type AuthLayoutProps = {
  children: ReactNode
  aside?: AuthAsideCopy
  /** Browser tab title, e.g. "Sign in" becomes "Sign in · Volta.ai". */
  title?: string
}

/** Illustrative figures for the brand showcase (brief Part H sample system). Labels come from `authContent`. */
const SHOWCASE_STATS = [
  {
    icon: SunIcon,
    label: 'solarNow',
    value: '4.82',
    unit: 'kW',
    tone: 'text-solar',
    position: '-left-[14%] top-[8%]',
  },
  {
    icon: BatteryIcon,
    label: 'battery',
    value: '78',
    unit: '%',
    tone: 'text-volta',
    position: '-right-[16%] top-[44%]',
  },
  {
    icon: RupeeIcon,
    label: 'savedToday',
    value: '₹186',
    unit: '',
    tone: 'text-gold',
    position: '-left-[6%] bottom-[2%]',
  },
] as const

const PRINCIPLES = [
  { icon: ShieldCheckIcon, text: 'realNumbers' },
  { icon: LockIcon, text: 'yourSaySo' },
] as const

/**
 * Split-screen auth shell: the form column always fits a single viewport
 * (≥ 680px tall) and the brand showcase stays pinned on large screens.
 */
export function AuthLayout({ children, aside, title }: AuthLayoutProps) {
  const t = authContent.layout
  return (
    <div className="grid min-h-dvh bg-bg lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
      <DocumentTitle page={title} />
      <div className="relative flex min-h-dvh flex-col px-5 py-5 sm:px-10 sm:py-7 short:sm:py-4">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_0%_0%,rgba(255,140,30,0.08),transparent_40%)]"
        />
        <header className="relative flex items-center justify-between">
          <Link to="/" aria-label={t.homeLabel} className="rounded-full">
            <BrandMark />
          </Link>
        </header>

        <main className="relative flex flex-1 items-center justify-center py-8 short:py-3">
          <div className="w-full max-w-[400px]">{children}</div>
        </main>

        <footer className="relative text-[11px] text-mute">© {new Date().getFullYear()} Volta.ai</footer>
      </div>

      <AuthShowcase {...(aside ?? t.defaultAside)} copy={t} />
    </div>
  )
}

function AuthShowcase({ title, body, copy }: AuthAsideCopy & { copy: AuthCopy['layout'] }) {
  return (
    <aside className="hidden p-3 lg:sticky lg:top-0 lg:block lg:h-dvh" aria-label={copy.asideLabel}>
      <div className="relative flex h-full flex-col overflow-hidden rounded-[28px] border border-white/[0.06] bg-obsidian px-10 py-10 text-white short:py-8 xl:px-14">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_60%_38%,rgba(255,106,19,0.22),transparent_45%),radial-gradient(circle_at_100%_100%,rgba(255,199,44,0.08),transparent_40%)]"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 [background-image:linear-gradient(rgba(199,203,209,0.05)_1px,transparent_1px),linear-gradient(90deg,rgba(199,203,209,0.05)_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(circle_at_60%_40%,black,transparent_70%)]"
        />

        <div className="relative flex min-h-0 flex-1 items-center justify-center">
          <div className="relative aspect-square w-[min(62%,46dvh,360px)]">
            <SunCore className="absolute inset-[12%]" />
            {SHOWCASE_STATS.map(({ icon: Icon, label, value, unit, tone, position }) => (
              <div
                key={label}
                className={cn(
                  'absolute flex items-center gap-3 rounded-[14px] border border-white/10 bg-graphite/70 px-3.5 py-2.5 shadow-[0_12px_32px_rgba(0,0,0,0.45)] backdrop-blur-xl',
                  position,
                )}
              >
                <span className={cn('grid size-8 place-items-center rounded-full bg-white/[0.06]', tone)}>
                  <Icon size={16} />
                </span>
                <span className="flex flex-col">
                  <span className="text-[10px] tracking-[0.08em] text-steel uppercase">
                    {copy.stats[label]}
                  </span>
                  <span className="font-mono text-[15px] font-medium tabular-nums">
                    {value}
                    {unit && <span className="ml-0.5 text-[11px] text-steel">{unit}</span>}
                  </span>
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="relative max-w-[440px]">
          <p className="font-display text-[clamp(26px,2.4vw,34px)] leading-[1.1] font-semibold tracking-[-0.03em]">
            {title}
          </p>
          <p className="mt-3 text-[14px] text-silver">{body}</p>
          <ul className="mt-6 flex flex-wrap gap-2 short:mt-4">
            {PRINCIPLES.map(({ icon: Icon, text }) => (
              <li
                key={text}
                className="flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-[12px] text-silver"
              >
                <Icon size={14} className="text-solar" />
                {copy.principles[text]}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </aside>
  )
}

export function AuthPanel({
  eyebrow,
  title,
  subtitle,
  children,
}: {
  eyebrow: string
  title: string
  subtitle?: string
  children: ReactNode
}) {
  return (
    <section>
      <p className="text-[11px] font-medium tracking-[0.16em] text-eyebrow uppercase">{eyebrow}</p>
      <h1 className="mt-2 font-display text-[28px] leading-[1.1] font-semibold tracking-[-0.03em] text-ink sm:text-[32px] short:sm:text-[28px]">
        {title}
      </h1>
      {subtitle && <p className="mt-2 text-[14px] leading-relaxed text-pretty text-ink-2">{subtitle}</p>}
      <div className="mt-7 short:mt-5">{children}</div>
    </section>
  )
}

/** Form-level error banner shared by the auth forms. */
export function AuthFormError({ message }: { message?: string }) {
  if (!message) return null
  return (
    <p
      role="alert"
      className="rounded-[10px] border border-danger/40 bg-danger/10 px-3.5 py-2.5 text-[13px] text-danger"
    >
      {message}
    </p>
  )
}
