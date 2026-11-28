import { TESTIMONIALS } from '@/content/landing'
import { Reveal } from './Reveal'
import { Section, SectionHeading } from './SectionHeading'

export function Testimonials() {
  return (
    <Section>
      <SectionHeading eyebrow="Homes on Volta" title="Calmer evenings, smaller bills." />
      <ul className="mt-12 grid gap-4 md:grid-cols-3">
        {TESTIMONIALS.map((t, i) => (
          <Reveal key={t.name} delay={i * 0.08}>
            <li className="flex h-full flex-col rounded-[20px] border border-line bg-surface p-7">
              <blockquote className="text-[16px] leading-relaxed text-ink">“{t.quote}”</blockquote>
              <p className="mt-auto pt-8 text-[14px] font-medium text-ink">{t.name}</p>
              <p className="font-mono text-[12px] text-mute">{t.meta}</p>
            </li>
          </Reveal>
        ))}
      </ul>
    </Section>
  )
}
