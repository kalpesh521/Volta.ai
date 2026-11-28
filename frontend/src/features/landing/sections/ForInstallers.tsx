import { ButtonLink } from '@/components/ui/Button'
import { ArrowRightIcon, CheckIcon, CloseIcon } from '@/components/ui/icons'
import { Section, SectionHeading } from './SectionHeading'

const CAN_SEE = ['System health', 'Inverter details and faults', 'Warnings and sensor status'] as const
const CANNOT_SEE = ['Chats with Suryaa', 'Preferences', 'Bills'] as const

export function ForInstallers() {
  return (
    <Section id="installers" className="grid items-center gap-12 lg:grid-cols-2 lg:gap-20">
      <div>
        <SectionHeading
          eyebrow="For installers"
          title="Give your customers a smarter system."
          body="See health and faults across the homes you look after, never private data. Fleet console coming soon."
        />
        <ButtonLink href="#contact" variant="secondary" className="mt-8" icon={<ArrowRightIcon size={16} />}>
          Partner with Volta
        </ButtonLink>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-[20px] border border-line p-6">
          <p className="text-[13px] font-medium text-ink">Installers can see</p>
          <ul className="mt-4 space-y-3 text-[14px] text-ink-2">
            {CAN_SEE.map((item) => (
              <li key={item} className="flex items-center gap-2">
                <CheckIcon size={15} className="text-success" /> {item}
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-[20px] border border-line p-6">
          <p className="text-[13px] font-medium text-ink">Installers can’t see</p>
          <ul className="mt-4 space-y-3 text-[14px] text-ink-2">
            {CANNOT_SEE.map((item) => (
              <li key={item} className="flex items-center gap-2">
                <CloseIcon size={15} className="text-danger" /> {item}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Section>
  )
}
