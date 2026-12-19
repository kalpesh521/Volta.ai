/** One label/value line in a bill or bank breakdown; `strong` marks the total under a rule. */
export function DetailRow({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div
      className={
        strong ? 'flex justify-between gap-3 border-t border-line pt-3' : 'flex justify-between gap-3'
      }
    >
      <span className={strong ? 'text-ink-2' : 'text-mute'}>{label}</span>
      <span className={strong ? 'text-right font-mono text-accent-ink' : 'text-right font-mono text-ink'}>
        {value}
      </span>
    </div>
  )
}
