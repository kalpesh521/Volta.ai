import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

const CHANNELS = [
  { name: 'Web', live: true },
  { name: 'Mobile', live: true },
  { name: 'Email', live: true },
  { name: 'WhatsApp · soon', live: false },
] as const

export function ChannelsCard() {
  return (
    <CardShell title="Everything lands in the app">
      <ul className="grid grid-cols-2 gap-2">
        {CHANNELS.map(({ name, live }) => (
          <li
            key={name}
            className={cn(
              'flex items-center gap-2 rounded-[12px] px-3 py-3 text-[13px]',
              live ? 'bg-thumb text-ink' : 'border border-dashed border-line-strong text-mute',
            )}
          >
            <span className={cn('size-1.5 rounded-full', live ? 'bg-success' : 'bg-steel')} />
            {name}
          </li>
        ))}
      </ul>
    </CardShell>
  )
}
