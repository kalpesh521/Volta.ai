import type { ComponentType } from 'react'
import { GlassCard } from '@/components/ui/GlassCard'
import { BulbIcon, ArrowRightIcon, EyeIcon, RupeeIcon } from '@/components/ui/icons'
import { ANSWER_PARTS } from '@/content/landing'
import { Reveal } from './Reveal'
import { Section, SectionHeading } from './SectionHeading'

const ICONS: Record<(typeof ANSWER_PARTS)[number]['key'], ComponentType<{ size?: number }>> = {
  observation: EyeIcon,
  explanation: BulbIcon,
  recommendation: ArrowRightIcon,
  impact: RupeeIcon,
}

export function HowSuryaaAnswers() {
  return (
    <Section id="suryaa" className="grid items-center gap-12 lg:grid-cols-2 lg:gap-20">
      <SectionHeading
        eyebrow="How Suryaa answers"
        title="Numbers come from your system. Suryaa only explains them."
        body="Every answer follows the same shape, so you always know what was seen, why it matters, what to do and what it is worth. If the data is old, it tells you."
      />
      <Reveal>
        <GlassCard className="p-6 lg:p-8">
          <p className="mb-6 w-fit rounded-[14px] rounded-br-[4px] bg-surface-2 px-4 py-2 text-[14px] text-ink">
            Will my battery last tonight?
          </p>
          <ol className="space-y-5">
            {ANSWER_PARTS.map(({ key, label, text }) => {
              const Icon = ICONS[key]
              return (
                <li key={key} className="flex gap-4">
                  <span className="grid size-8 shrink-0 place-items-center rounded-full border border-line text-accent-ink">
                    <Icon size={15} />
                  </span>
                  <div>
                    <p className="text-[11px] tracking-[0.04em] text-mute uppercase">{label}</p>
                    <p className="mt-1 text-[15px] text-ink">{text}</p>
                  </div>
                </li>
              )
            })}
          </ol>
          <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-line pt-4 text-[12px]">
            <span className="font-mono text-mute">Based on data from 14:32</span>
            <span className="rounded-full bg-success/15 px-2.5 py-0.5 text-success">High confidence</span>
            <span className="ml-auto text-ink-2">Show the numbers</span>
          </div>
        </GlassCard>
      </Reveal>
    </Section>
  )
}
