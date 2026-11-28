import { CheckIcon, FileIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

const FIELDS = [
  { label: 'Imported', value: '64 kWh', confidence: 99 },
  { label: 'Exported', value: '182 kWh', confidence: 97 },
  { label: 'Billing period', value: 'Oct 12 – Nov 11', confidence: 64 },
] as const

const LOW_CONFIDENCE = 80

export function BillCard() {
  return (
    <CardShell>
      <div className="mb-4 flex items-center gap-3">
        <span className="grid size-9 place-items-center rounded-[10px] bg-surface-2 text-ink-2">
          <FileIcon size={18} />
        </span>
        <p className="flex-1 truncate font-mono text-[13px] text-ink">electricity-bill-nov.pdf</p>
        <span className="text-[12px] font-medium text-success">Read</span>
      </div>
      <dl className="space-y-1.5">
        {FIELDS.map(({ label, value, confidence }) => {
          const low = confidence < LOW_CONFIDENCE
          return (
            <div
              key={label}
              className={cn(
                'flex items-center justify-between rounded-[10px] px-3 py-2 text-[13px]',
                low ? 'border border-volta/40 bg-volta/10' : 'bg-thumb',
              )}
            >
              <dt className="text-ink-2">{label}</dt>
              <dd className="font-mono text-[12px] text-ink tabular">
                {value} ·{' '}
                <span className={low ? 'text-accent-ink' : 'text-mute'}>
                  {low ? `${confidence}% · confirm` : `${confidence}%`}
                </span>
              </dd>
            </div>
          )
        })}
      </dl>
      <p className="mt-4 flex items-center gap-2 text-[12px] text-success">
        <CheckIcon size={14} /> Bill matches your meter
      </p>
    </CardShell>
  )
}
