import { CheckIcon, CloudIcon, HomeIcon, SendIcon } from '@/components/ui/icons'
import type { ConnectorProvider } from '@/api/endpoints/connectors'
import { cn } from '@/lib/cn'
import { providerCards, type ProviderKind } from './providerCard'

const KIND_ICON: Record<ProviderKind, typeof CloudIcon> = {
  cloud: CloudIcon,
  local: HomeIcon,
  push: SendIcon,
}
const KIND_TAG: Record<ProviderKind, string> = { cloud: 'Cloud', local: 'Home network', push: 'Push' }

type ProviderPickerProps = {
  providers: readonly ConnectorProvider[]
  value: string | null
  onChange: (id: string) => void
  describedBy?: string
}

/**
 * The inverter picker as a set of cards: brand, how it connects and how fresh the numbers will be, so the user can
 * pick without knowing API names. Real radio inputs underneath, so arrow keys and screen readers work as usual.
 */
export function ProviderPicker({ providers, value, onChange, describedBy }: ProviderPickerProps) {
  const cards = providerCards(providers)
  return (
    <fieldset aria-describedby={describedBy}>
      <legend className="mb-2.5 text-[11px] font-medium tracking-[0.06em] text-mute uppercase">
        Where should Volta read your data from?
      </legend>
      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map((card) => {
          const Icon = KIND_ICON[card.kind]
          const selected = card.id === value
          return (
            <label
              key={card.id}
              className={cn(
                'group relative flex gap-3 rounded-[14px] border p-3.5 transition-all duration-200',
                card.available ? 'cursor-pointer' : 'cursor-not-allowed opacity-55',
                selected
                  ? 'border-volta/70 bg-volta/[0.07] shadow-[0_0_0_3px_rgba(255,106,19,0.12)]'
                  : 'border-line bg-surface-2/40',
                card.available &&
                  !selected &&
                  'hover:-translate-y-0.5 hover:border-line-strong hover:bg-surface-2/70',
                'has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-volta',
              )}
            >
              <input
                type="radio"
                name="inverter-provider"
                value={card.id}
                checked={selected}
                disabled={!card.available}
                onChange={() => onChange(card.id)}
                className="sr-only"
              />
              <span
                aria-hidden
                className={cn(
                  'grid size-10 shrink-0 place-items-center rounded-[11px] font-mono text-[13px] font-semibold',
                  selected ? 'bg-sunrise text-obsidian' : 'bg-surface-2 text-ink-2 ring-1 ring-line',
                )}
              >
                {card.available && card.kind === 'push' ? <SendIcon size={16} /> : card.initials}
              </span>
              <span className="min-w-0 flex-1 pr-5">
                <span className="block text-[14px] leading-tight font-medium text-ink">{card.name}</span>
                <span className="mt-1 block text-[12px] leading-snug text-ink-2">{card.how}</span>
                <span className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-mute">
                  {card.available ? (
                    <>
                      <span className="inline-flex items-center gap-1">
                        <Icon size={11} aria-hidden /> {KIND_TAG[card.kind]}
                      </span>
                      <span aria-hidden>·</span>
                      <span>{card.cadence}</span>
                    </>
                  ) : (
                    <span className="rounded-full border border-line-strong px-2 py-px text-[10px]">
                      Coming soon
                    </span>
                  )}
                </span>
              </span>
              {selected && (
                <span
                  aria-hidden
                  className="absolute top-2.5 right-2.5 grid size-5 place-items-center rounded-full bg-volta text-obsidian"
                >
                  <CheckIcon size={12} strokeWidth={2.6} />
                </span>
              )}
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}
