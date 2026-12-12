import { MotionConfig } from 'motion/react'
import type { ComponentType, ReactNode } from 'react'
import { Link } from 'react-router'
import { SuryaaOrb } from '@/components/app/Brand'
import { ButtonLink } from '@/components/ui/Button'
import { GlassCard } from '@/components/ui/GlassCard'
import {
  AlertIcon,
  ArrowRightIcon,
  BulbIcon,
  ChatIcon,
  CheckIcon,
  ChevronDownIcon,
  CloseIcon,
  EyeIcon,
  FileIcon,
  RefreshIcon,
  RupeeIcon,
  ShieldIcon,
  SparkleIcon,
  ThumbDownIcon,
  ThumbUpIcon,
} from '@/components/ui/icons'
import { suryaaContent, type AnswerPartKey, type PrincipleKey } from '@/content/marketing/suryaa'
import { Reveal } from '@/features/landing/sections/Reveal'
import { Section, SectionHeading } from '@/features/landing/sections/SectionHeading'
import { cn } from '@/lib/cn'
import { MarketingLayout } from '../MarketingLayout'
import { PageHero } from '../PageHero'

type IconComponent = ComponentType<{ size?: number; className?: string }>

const PART_ICONS: Record<AnswerPartKey, IconComponent> = {
  observation: EyeIcon,
  explanation: BulbIcon,
  recommendation: ArrowRightIcon,
  impact: RupeeIcon,
  data: RefreshIcon,
}

const PRINCIPLE_ICONS: Record<PrincipleKey, IconComponent> = {
  honest: AlertIcon,
  memory: SparkleIcon,
  refusal: ShieldIcon,
  feedback: ThumbUpIcon,
}

/* ------------------------------------------------------------------ */
/* Small shared bits                                                   */
/* ------------------------------------------------------------------ */

/** Marks a mock-up whose figures are sample data, not a real home. */
function IllustrativeTag({ className }: { className?: string }) {
  const t = suryaaContent
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full border border-line bg-chip px-2.5 py-0.5 font-mono text-[10px] tracking-[0.04em] text-mute uppercase',
        className,
      )}
    >
      {t.illustrativeLabel}
    </span>
  )
}

function UserBubble({ children }: { children: ReactNode }) {
  return (
    <p className="ml-auto w-fit max-w-[85%] rounded-[14px] rounded-br-[4px] bg-surface-2 px-4 py-2 text-[14px] text-ink">
      {children}
    </p>
  )
}

function SuryaaBubble({ children }: { children: ReactNode }) {
  return (
    <div className="flex items-start gap-3">
      <SuryaaOrb size={28} className="mt-0.5" />
      <div className="min-w-0 flex-1 rounded-[14px] rounded-tl-[4px] border border-line bg-surface/60 px-4 py-3 text-[14px] leading-relaxed text-ink">
        {children}
      </div>
    </div>
  )
}

/** Header row used by every mock-up card: Suryaa label + "Illustrative" tag. */
function MockHeader({ title }: { title?: string }) {
  const t = suryaaContent
  return (
    <div className="mb-5 flex items-center justify-between gap-3">
      <span className="flex items-center gap-2 text-[13px] font-medium text-ink">
        <ChatIcon size={15} className="text-accent-ink" />
        {title ?? t.assistantName}
      </span>
      <IllustrativeTag />
    </div>
  )
}

/** Decorative feedback buttons shown on every answer in the mock-ups. */
function FeedbackIcons() {
  return (
    <span className="flex items-center gap-1 text-mute" aria-hidden>
      <span className="grid size-7 place-items-center rounded-full border border-line">
        <ThumbUpIcon size={13} />
      </span>
      <span className="grid size-7 place-items-center rounded-full border border-line">
        <ThumbDownIcon size={13} />
      </span>
    </span>
  )
}

/* ------------------------------------------------------------------ */
/* 1. Hero                                                             */
/* ------------------------------------------------------------------ */

function HeroChat() {
  const t = suryaaContent
  const { chat } = t.hero
  return (
    <GlassCard className="mx-auto w-full max-w-[520px] p-5 sm:p-7">
      <MockHeader />
      <div className="space-y-4">
        <UserBubble>{chat.question}</UserBubble>
        <SuryaaBubble>{chat.answer}</SuryaaBubble>
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-4 text-[12px]">
        <span className="font-mono text-mute">{chat.dataTime}</span>
        <span className="rounded-full bg-success/15 px-2.5 py-0.5 text-success-ink">{chat.confidence}</span>
        <span className="ml-auto">
          <FeedbackIcons />
        </span>
      </div>
    </GlassCard>
  )
}

/* ------------------------------------------------------------------ */
/* 2. Five-part answer                                                 */
/* ------------------------------------------------------------------ */

function AnswerAnatomy() {
  const t = suryaaContent
  const { parts, showNumbers } = t.answer
  return (
    <Section id="answer" className="grid items-start gap-12 lg:grid-cols-2 lg:gap-20">
      <div>
        <SectionHeading eyebrow={t.answer.eyebrow} title={t.answer.title} body={t.answer.body} />
        <ol className="mt-10 grid gap-3 sm:grid-cols-2">
          {parts.map(({ key, label, purpose }, index) => {
            const Icon = PART_ICONS[key]
            return (
              <li
                key={key}
                className={cn(
                  'flex gap-4 rounded-[20px] border border-line p-5',
                  index === parts.length - 1 && 'sm:col-span-2',
                )}
              >
                <span className="grid size-9 shrink-0 place-items-center rounded-full border border-line text-accent-ink">
                  <Icon size={16} />
                </span>
                <div className="min-w-0">
                  <p className="font-mono text-[11px] text-mute">{String(index + 1).padStart(2, '0')}</p>
                  <p className="mt-0.5 text-[15px] font-medium text-ink">{label}</p>
                  <p className="mt-1 text-[14px] text-ink-2">{purpose}</p>
                </div>
              </li>
            )
          })}
        </ol>
      </div>

      <Reveal className="lg:sticky lg:top-24">
        <GlassCard className="p-5 sm:p-7 lg:p-8">
          <MockHeader title={t.answer.cardTitle} />
          <UserBubble>{t.answer.question}</UserBubble>
          <ol className="mt-6 space-y-5">
            {parts
              .filter((part) => part.key !== 'data')
              .map(({ key, label, example }) => {
                const Icon = PART_ICONS[key]
                return (
                  <li key={key} className="flex gap-4">
                    <span className="grid size-8 shrink-0 place-items-center rounded-full border border-line text-accent-ink">
                      <Icon size={15} />
                    </span>
                    <div className="min-w-0">
                      <p className="text-[11px] tracking-[0.04em] text-mute uppercase">{label}</p>
                      <p className="mt-1 text-[15px] text-ink">{example}</p>
                    </div>
                  </li>
                )
              })}
          </ol>

          <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-line pt-4 text-[12px]">
            <span className="font-mono text-mute">{parts.find((part) => part.key === 'data')?.example}</span>
            <span className="ml-auto">
              <FeedbackIcons />
            </span>
          </div>

          <details className="group mt-4 rounded-[14px] border border-line">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-3 rounded-[14px] px-4 py-3 text-[13px] font-medium text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-volta [&::-webkit-details-marker]:hidden">
              {showNumbers.label}
              <ChevronDownIcon size={16} className="text-mute transition-transform group-open:rotate-180" />
            </summary>
            <div className="border-t border-line px-4 py-4">
              <p className="text-[13px] text-ink-2">{showNumbers.intro}</p>
              <dl className="mt-3 space-y-2.5">
                {showNumbers.items.map(({ term, detail }) => (
                  <div key={term} className="grid gap-0.5 sm:grid-cols-[130px_minmax(0,1fr)] sm:gap-3">
                    <dt className="text-[12px] tracking-[0.04em] text-mute uppercase">{term}</dt>
                    <dd className="text-[13px] text-ink">{detail}</dd>
                  </div>
                ))}
              </dl>
            </div>
          </details>
        </GlassCard>
      </Reveal>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* 3. What you can ask                                                 */
/* ------------------------------------------------------------------ */

function WhatYouCanAsk() {
  const t = suryaaContent
  return (
    <Section id="prompts" className="border-t border-line">
      <SectionHeading eyebrow={t.prompts.eyebrow} title={t.prompts.title} body={t.prompts.body} />
      <ul className="mt-12 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {t.prompts.prompts.map((prompt) => (
          <li
            key={prompt}
            className="flex items-start gap-3 rounded-[20px] border border-line bg-surface/40 p-5 text-[15px] text-ink"
          >
            <SparkleIcon size={16} className="mt-0.5 shrink-0 text-accent-ink" />
            <span>“{prompt}”</span>
          </li>
        ))}
      </ul>
      <div className="mt-10 rounded-[20px] border border-line p-5 sm:p-6">
        <p className="flex items-center gap-3 text-[13px] font-medium text-ink">
          <SuryaaOrb size={20} thinking />
          {t.prompts.thinkingLabel}
        </p>
        <ol className="mt-4 flex flex-wrap gap-2">
          {t.prompts.thinkingSteps.map((step) => (
            <li
              key={step}
              className="rounded-full border border-line bg-chip px-3 py-1 font-mono text-[12px] text-ink-2"
            >
              {step}
            </li>
          ))}
        </ol>
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* 4. Documents with citations                                         */
/* ------------------------------------------------------------------ */

function FromYourDocuments() {
  const t = suryaaContent
  const { cited, notFound } = t.documents
  return (
    <Section
      id="documents"
      className="grid items-center gap-12 border-t border-line lg:grid-cols-2 lg:gap-20"
    >
      <div>
        <SectionHeading eyebrow={t.documents.eyebrow} title={t.documents.title} body={t.documents.body} />
        <ul className="mt-8 space-y-3 text-[15px] text-ink-2">
          {t.documents.points.map((point) => (
            <li key={point} className="flex items-start gap-3">
              <CheckIcon size={16} className="mt-1 shrink-0 text-success-ink" />
              {point}
            </li>
          ))}
        </ul>
      </div>

      <Reveal>
        <GlassCard className="p-5 sm:p-7 lg:p-8">
          <MockHeader />
          <div className="space-y-4">
            <UserBubble>{cited.question}</UserBubble>
            <SuryaaBubble>
              <p>{cited.answer}</p>
              <p className="mt-3 flex flex-wrap items-center gap-2">
                <span className="sr-only">{cited.sourceLabel}: </span>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-chip px-2.5 py-1 font-mono text-[12px] text-ink-2">
                  <FileIcon size={13} className="text-accent-ink" />
                  {cited.source}
                </span>
              </p>
            </SuryaaBubble>
          </div>
          <div className="mt-6 space-y-4 border-t border-line pt-6">
            <UserBubble>{notFound.question}</UserBubble>
            <SuryaaBubble>{notFound.answer}</SuryaaBubble>
          </div>
        </GlassCard>
      </Reveal>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* 5a. Principles                                                      */
/* ------------------------------------------------------------------ */

function Principles() {
  const t = suryaaContent
  return (
    <Section id="principles" className="border-t border-line">
      <SectionHeading eyebrow={t.principles.eyebrow} title={t.principles.title} body={t.principles.body} />
      <ul className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {t.principles.items.map((principle) => {
          const Icon = PRINCIPLE_ICONS[principle.key]
          return (
            <li key={principle.key} className="flex flex-col rounded-[20px] border border-line p-6">
              <span className="grid size-10 place-items-center rounded-full border border-line text-accent-ink">
                <Icon size={18} />
              </span>
              <h3 className="mt-5 font-display text-[19px] font-semibold tracking-[-0.01em] text-ink">
                {principle.title}
              </h3>
              <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{principle.body}</p>
              {principle.sample && (
                <p className="mt-4 rounded-[14px] bg-surface-2 px-4 py-3 text-[13px] leading-relaxed text-ink">
                  “{principle.sample}”
                </p>
              )}
              {principle.key === 'feedback' && (
                <div className="mt-4">
                  <FeedbackIcons />
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* 5b. Device actions via confirmation card                            */
/* ------------------------------------------------------------------ */

function ConfirmationCardMock() {
  const t = suryaaContent
  const { card } = t.actions
  return (
    <GlassCard className="p-5 sm:p-7 lg:p-8">
      <MockHeader />
      <UserBubble>{card.request}</UserBubble>
      <div className="mt-5 rounded-[18px] border border-volta/70 bg-surface/60 p-5">
        <div className="flex items-center justify-between gap-3">
          <p className="min-w-0 text-[14px] font-medium text-ink">{card.title}</p>
          <span className="flex shrink-0 items-center gap-2 font-mono text-[12px] text-accent-ink">
            <svg viewBox="0 0 20 20" className="size-4 -rotate-90" aria-hidden>
              <circle
                cx="10"
                cy="10"
                r="8"
                fill="none"
                stroke="currentColor"
                strokeOpacity="0.25"
                strokeWidth="2"
              />
              <circle
                cx="10"
                cy="10"
                r="8"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeDasharray="50.27"
                strokeDashoffset="0"
                strokeLinecap="round"
              />
            </svg>
            {card.expiry}
          </span>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-3">
          {card.rows.map(({ label, detail }) => (
            <div key={label} className="rounded-[12px] border border-line px-3 py-2">
              <dt className="text-[11px] tracking-[0.04em] text-mute uppercase">{label}</dt>
              <dd className="mt-0.5 text-[14px] text-ink">{detail}</dd>
            </div>
          ))}
        </dl>
        <ul className="mt-4 space-y-2 text-[13px] text-ink-2">
          {card.checklist.map((item) => (
            <li key={item} className="flex items-center gap-2">
              <CheckIcon size={14} className="shrink-0 text-success-ink" />
              {item}
            </li>
          ))}
        </ul>
        <div className="mt-5 flex flex-wrap gap-2" aria-hidden>
          <span className="inline-flex h-9 items-center rounded-[12px] bg-sunrise px-4 text-[13px] font-semibold text-obsidian">
            {card.confirm}
          </span>
          <span className="inline-flex h-9 items-center rounded-[12px] border border-line-strong px-4 text-[13px] text-ink">
            {card.cancel}
          </span>
        </div>
      </div>
      <ul className="mt-5 space-y-2 text-[13px] text-ink-2">
        <li className="flex items-start gap-2">
          <RefreshIcon size={14} className="mt-0.5 shrink-0 text-mute" />
          {card.expired}
        </li>
        <li className="flex items-start gap-2">
          <CloseIcon size={14} className="mt-0.5 shrink-0 text-danger-ink" />
          {card.reserve}
        </li>
      </ul>
    </GlassCard>
  )
}

function DeviceActions() {
  const t = suryaaContent
  return (
    <Section id="actions" className="grid items-center gap-12 border-t border-line lg:grid-cols-2 lg:gap-20">
      <div>
        <SectionHeading eyebrow={t.actions.eyebrow} title={t.actions.title} body={t.actions.body} />
        <ul className="mt-8 space-y-3 text-[15px] text-ink-2">
          {t.actions.points.map((point) => (
            <li key={point} className="flex items-start gap-3">
              <CheckIcon size={16} className="mt-1 shrink-0 text-success-ink" />
              {point}
            </li>
          ))}
        </ul>
        <p className="mt-6 inline-flex items-start gap-2 rounded-full border border-line bg-chip px-3.5 py-1.5 text-[12px] text-ink-2">
          <ShieldIcon size={14} className="mt-px shrink-0 text-accent-ink" />
          {t.actions.safetyBadge}
        </p>
        <p className="mt-8">
          <Link
            to={t.actions.link.href}
            className="group/link inline-flex items-center gap-1.5 text-[14px] font-medium text-accent-ink hover:underline hover:underline-offset-4"
          >
            {t.actions.link.label}
            <ArrowRightIcon
              size={14}
              className="transition-transform duration-300 group-hover/link:translate-x-0.5"
            />
          </Link>
        </p>
      </div>
      <Reveal>
        <ConfirmationCardMock />
      </Reveal>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* 6. Coming soon                                                      */
/* ------------------------------------------------------------------ */

function ComingSoon() {
  const t = suryaaContent
  return (
    <Section id="coming-soon" className="border-t border-line">
      <div className="grid items-end gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] lg:gap-20">
        <SectionHeading eyebrow={t.comingSoonLabel} title={t.comingSoon.title} body={t.comingSoon.body} />
        <ul className="flex flex-wrap gap-3">
          {t.comingSoon.items.map((item) => (
            <li
              key={item}
              className="rounded-full border border-dashed border-line-strong px-4 py-2 text-[14px] text-ink"
            >
              {item}
            </li>
          ))}
        </ul>
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* Page                                                                */
/* ------------------------------------------------------------------ */

export default function SuryaaPage() {
  const t = suryaaContent
  return (
    <MarketingLayout title="Suryaa, your AI energy assistant">
      {/* Scroll reveals drop their movement when the visitor prefers reduced motion. */}
      <MotionConfig reducedMotion="user">
        <PageHero
          eyebrow={t.hero.eyebrow}
          title={t.hero.title}
          body={<p>{t.hero.body}</p>}
          actions={
            <>
              <ButtonLink href={t.hero.primaryCta.href} size="lg" icon={<ArrowRightIcon size={16} />}>
                {t.hero.primaryCta.label}
              </ButtonLink>
              <ButtonLink href={t.hero.secondaryCta.href} size="lg" variant="secondary">
                {t.hero.secondaryCta.label}
              </ButtonLink>
            </>
          }
          aside={<HeroChat />}
        />
        <AnswerAnatomy />
        <WhatYouCanAsk />
        <FromYourDocuments />
        <Principles />
        <DeviceActions />
        <ComingSoon />
      </MotionConfig>
    </MarketingLayout>
  )
}
