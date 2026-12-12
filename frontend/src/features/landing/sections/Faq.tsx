import { useId, useState } from 'react'
import { PlusIcon } from '@/components/ui/icons'
import { faqContent } from '@/content/landing'
import { cn } from '@/lib/cn'
import { Section, SectionHeading } from './SectionHeading'

export function Faq() {
  const [open, setOpen] = useState<number | null>(0)
  const baseId = useId()
  const t = faqContent

  return (
    <Section id="faq" className="grid gap-12 lg:grid-cols-[1fr_1.4fr] lg:gap-20">
      <SectionHeading eyebrow={t.eyebrow} title={t.title} />
      <ul className="divide-y divide-line border-y border-line">
        {t.items.map((item, i) => {
          const expanded = open === i
          const panelId = `${baseId}-panel-${i}`
          return (
            <li key={i}>
              <h3>
                <button
                  type="button"
                  aria-expanded={expanded}
                  aria-controls={panelId}
                  onClick={() => setOpen(expanded ? null : i)}
                  className="flex min-h-16 w-full items-center justify-between gap-6 py-5 text-left text-[16px] font-medium text-ink"
                >
                  {item.q}
                  <PlusIcon
                    size={18}
                    className={cn(
                      'shrink-0 text-mute transition-transform duration-300',
                      expanded && 'rotate-45 text-volta-ink',
                    )}
                  />
                </button>
              </h3>
              <div
                id={panelId}
                role="region"
                className={cn(
                  'grid transition-[grid-template-rows] duration-300 ease-out-expo',
                  expanded ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]',
                )}
              >
                <p className="overflow-hidden pr-10 text-[15px] leading-relaxed text-ink-2">
                  <span className="block pb-6">{item.a}</span>
                </p>
              </div>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}
