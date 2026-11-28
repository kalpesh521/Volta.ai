import type { ComponentType } from 'react'
import { CheckIcon, EyeIcon, LockIcon, PowerIcon } from '@/components/ui/icons'
import { SAFETY_PILLARS } from '@/content/landing'
import { Reveal } from './Reveal'
import { Section, SectionHeading } from './SectionHeading'

const ICONS: Record<(typeof SAFETY_PILLARS)[number]['key'], ComponentType<{ size?: number }>> = {
  approve: CheckIcon,
  lock: LockIcon,
  kill: PowerIcon,
  privacy: EyeIcon,
}

export function SafetyPrivacy() {
  return (
    <div className="bg-page">
      <Section id="safety">
        <SectionHeading
          eyebrow="Safety & privacy"
          title="Safe by design. Private by default."
          body="Deterministic safety checks run before any device command. Nothing in your home moves without your say-so."
        />
        <ul className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {SAFETY_PILLARS.map((pillar, i) => {
            const Icon = ICONS[pillar.key]
            return (
              <Reveal key={pillar.key} delay={i * 0.06}>
                <li className="h-full rounded-[20px] border border-line bg-surface p-6">
                  <span className="grid size-12 place-items-center rounded-full bg-[linear-gradient(145deg,#FFFFFF,#C7CBD1_55%,#8A9099)] text-obsidian shadow-[inset_0_1px_0_#fff,0_6px_18px_rgba(0,0,0,0.25)]">
                    <Icon size={20} />
                  </span>
                  <h3 className="mt-6 text-[17px] font-medium text-ink">{pillar.title}</h3>
                  <p className="mt-2 text-[14px] leading-relaxed text-ink-2">{pillar.body}</p>
                </li>
              </Reveal>
            )
          })}
        </ul>
      </Section>
    </div>
  )
}
