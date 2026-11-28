import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { BrandMark, SunCore } from '@/components/app/Brand'

type AuthLayoutProps = { children: ReactNode; aside?: { title: string; body: string } }

export function AuthLayout({
  children,
  aside = {
    title: 'Your sun, fully understood.',
    body: 'Real numbers. Clear answers. Control stays with you.',
  },
}: AuthLayoutProps) {
  return (
    <div className="relative min-h-dvh overflow-hidden bg-bg bg-[radial-gradient(circle_at_78%_42%,rgba(255,106,19,0.16),transparent_38%),radial-gradient(circle_at_0%_100%,rgba(255,140,30,0.07),transparent_30%)]">
      <header className="px-5 pt-6 sm:px-[42px] sm:pt-8">
        <Link to="/" aria-label="Volta home">
          <BrandMark />
        </Link>
      </header>
      <main className="mx-auto grid w-full max-w-[1210px] items-center gap-10 px-4 py-10 sm:px-8 lg:min-h-[calc(100dvh-120px)] lg:grid-cols-[minmax(0,500px)_1fr] lg:gap-[34px] lg:py-0">
        <div className="w-full">{children}</div>
        <div className="hidden flex-col items-center text-center lg:flex">
          <SunCore className="w-[300px] xl:w-[340px]" />
          <p className="mt-12 font-display text-[28px] font-semibold tracking-[-0.03em] text-ink">
            {aside.title}
          </p>
          <p className="mt-4 text-[13px] text-ink-2">{aside.body}</p>
        </div>
      </main>
    </div>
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
    <section className="rounded-[22px] border border-line bg-[rgba(22,23,26,0.94)] p-6 shadow-card backdrop-blur-xl sm:p-[30px] [[data-theme=light]_&]:bg-white/95">
      <p className="text-[10px] font-medium tracking-[0.16em] text-eyebrow uppercase">{eyebrow}</p>
      <h1 className="mt-2 font-display text-[28px] leading-tight font-semibold tracking-[-0.03em] text-ink sm:text-[31px]">
        {title}
      </h1>
      {subtitle && <p className="mt-2 text-[13px] text-ink-2">{subtitle}</p>}
      <div className="mt-7">{children}</div>
    </section>
  )
}
