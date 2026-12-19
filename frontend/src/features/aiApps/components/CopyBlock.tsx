import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/Button'
import { CheckIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'

type CopyState = 'idle' | 'copied' | 'failed'

const COPIED_RESET_MS = 2000

/** A read-only value (command, URL or token) with a Copy button and a screen-reader announcement. */
export function CopyBlock({
  label,
  value,
  secret = false,
}: {
  label: string
  value: string
  secret?: boolean
}) {
  const [state, setState] = useState<CopyState>('idle')

  useEffect(() => {
    if (state !== 'copied') return
    const id = window.setTimeout(() => setState('idle'), COPIED_RESET_MS)
    return () => window.clearTimeout(id)
  }, [state])

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setState('copied')
    } catch {
      setState('failed')
    }
  }

  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-[11px] tracking-[0.04em] text-ink-2 uppercase">{label}</span>
      <div className="flex items-start gap-2 rounded-[10px] border border-line bg-field p-2.5">
        <code
          className={cn(
            'min-w-0 flex-1 font-mono text-[12px] leading-relaxed break-all text-ink select-all',
            secret && 'tracking-tight',
          )}
        >
          {value}
        </code>
        <Button
          size="xs"
          variant="subtle"
          className="shrink-0"
          aria-label={`Copy ${label.toLowerCase()}`}
          onClick={() => void copy()}
          icon={state === 'copied' ? <CheckIcon size={13} /> : undefined}
        >
          {state === 'copied' ? 'Copied' : 'Copy'}
        </Button>
      </div>
      <span role="status" className={cn('text-[11px] text-danger-ink', state !== 'failed' && 'sr-only')}>
        {state === 'failed'
          ? 'Copy failed. Select the text and copy it by hand.'
          : state === 'copied'
            ? 'Copied'
            : ''}
      </span>
    </div>
  )
}
