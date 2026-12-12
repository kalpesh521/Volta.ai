import type { ComponentType, ReactNode } from 'react'
import { Link } from 'react-router'
import { useAppSelector } from '@/app/hooks'
import { ArrowRightIcon, ChatIcon, SparkleIcon, UsersIcon } from '@/components/ui/icons'
import { SUPPORT_EMAIL, supportContent } from '@/content/support'
import { selectAuthStatus } from '@/features/auth/authSlice'
import { Faq } from '@/features/landing/sections/Faq'
import { MarketingLayout } from '@/features/marketing/MarketingLayout'
import { ContactForm } from './ContactForm'

const FORM_ID = 'contact-form'

type IconType = ComponentType<{ size?: number; className?: string }>

function scrollToForm() {
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  document.getElementById(FORM_ID)?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
}

export default function ContactPage() {
  const signedIn = useAppSelector(selectAuthStatus) === 'authenticated'
  const copy = supportContent
  const t = copy.page

  return (
    <MarketingLayout cta={false} title="Help & support">
      <div className="relative">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 h-[560px] bg-[radial-gradient(ellipse_at_70%_0%,rgba(255,106,19,0.14),transparent_55%),radial-gradient(ellipse_at_0%_20%,rgba(255,199,44,0.07),transparent_45%)]"
        />

        <section className="relative mx-auto max-w-[1440px] px-4 pt-14 pb-10 sm:px-8 lg:px-12 lg:pt-20">
          <p className="eyebrow">{t.eyebrow}</p>
          <h1 className="mt-4 max-w-[760px] font-display text-[40px] leading-[1.02] font-semibold tracking-[-0.035em] text-balance text-ink sm:text-[56px]">
            {t.title}
          </h1>
          <p className="mt-5 max-w-[620px] text-[16px] leading-relaxed text-ink-2 sm:text-[17px]">
            {t.intro}
          </p>
          <ul className="mt-7 flex flex-wrap gap-2.5">
            <Chip>{t.typicalReply}</Chip>
            <Chip>{t.hours}</Chip>
          </ul>
        </section>

        <section className="relative mx-auto grid max-w-[1440px] gap-10 px-4 pb-20 sm:px-8 lg:px-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:gap-14 lg:pb-28">
          <div className="flex flex-col gap-10">
            <div>
              <h2 className="text-[13px] font-medium tracking-[0.08em] text-mute uppercase">
                {t.getHelpFaster}
              </h2>
              <ul className="mt-4 flex flex-col gap-3">
                <ChannelCard
                  icon={SparkleIcon}
                  title={t.suryaa.title}
                  body={t.suryaa.body}
                  action={
                    <Link
                      to={signedIn ? '/app/suryaa' : '/login?next=/app/suryaa'}
                      className="inline-flex items-center gap-1.5 text-[13px] font-medium text-accent-ink hover:underline"
                    >
                      {signedIn ? t.suryaa.open : t.suryaa.signInToAsk} <ArrowRightIcon size={14} />
                    </Link>
                  }
                />
                <ChannelCard
                  icon={ChatIcon}
                  title={t.emailSupport.title}
                  body={t.emailSupport.body}
                  action={
                    <a
                      href={`mailto:${SUPPORT_EMAIL}`}
                      className="inline-flex items-center gap-1.5 font-mono text-[13px] text-accent-ink hover:underline"
                    >
                      {SUPPORT_EMAIL}
                    </a>
                  }
                />
                <ChannelCard
                  icon={UsersIcon}
                  title={t.installers.title}
                  body={t.installers.body}
                  action={
                    <Link
                      to="?topic=installer"
                      replace
                      preventScrollReset
                      onClick={scrollToForm}
                      className="inline-flex items-center gap-1.5 text-[13px] font-medium text-accent-ink hover:underline"
                    >
                      {t.installers.action} <ArrowRightIcon size={14} />
                    </Link>
                  }
                />
              </ul>
            </div>

            <div>
              <h2 className="text-[13px] font-medium tracking-[0.08em] text-mute uppercase">
                {t.popularTopics}
              </h2>
              <ul className="mt-4 grid gap-3 sm:grid-cols-2">
                {copy.helpTopics.map((item) => (
                  <li key={item.topic}>
                    <Link
                      to={`?topic=${item.topic}`}
                      replace
                      preventScrollReset
                      onClick={scrollToForm}
                      className="group flex h-full flex-col rounded-[16px] border border-line bg-surface/60 p-4 transition-colors hover:border-volta/50 hover:bg-surface"
                    >
                      <span className="flex items-center justify-between gap-3 text-[14px] font-medium text-ink">
                        {item.title}
                        <ArrowRightIcon
                          size={14}
                          className="shrink-0 text-mute transition-transform group-hover:translate-x-0.5 group-hover:text-volta-ink"
                        />
                      </span>
                      <span className="mt-1.5 text-[13px] leading-relaxed text-ink-2">{item.body}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="lg:sticky lg:top-24 lg:self-start">
            <div
              id={FORM_ID}
              className="relative scroll-mt-24 rounded-[22px] border border-line bg-surface [background-image:var(--t-card-bg)] p-5 shadow-card sm:p-8"
            >
              <ContactForm id="support-form" />
            </div>
          </div>
        </section>

        <div className="border-t border-line">
          <Faq />
        </div>
      </div>
    </MarketingLayout>
  )
}

function Chip({ children }: { children: ReactNode }) {
  return (
    <li className="inline-flex items-center gap-2 rounded-full border border-line bg-surface/60 px-3.5 py-1.5 text-[13px] text-ink-2 backdrop-blur">
      {children}
    </li>
  )
}

function ChannelCard({
  icon: Icon,
  title,
  body,
  action,
}: {
  icon: IconType
  title: string
  body: string
  action: ReactNode
}) {
  return (
    <li className="flex gap-4 rounded-[18px] border border-line bg-surface/60 p-5">
      <span className="grid size-10 shrink-0 place-items-center rounded-[12px] bg-volta/10 text-volta-ink">
        <Icon size={20} />
      </span>
      <div className="min-w-0">
        <h3 className="text-[15px] font-medium text-ink">{title}</h3>
        <p className="mt-1 text-[13px] leading-relaxed text-ink-2">{body}</p>
        <div className="mt-3">{action}</div>
      </div>
    </li>
  )
}
