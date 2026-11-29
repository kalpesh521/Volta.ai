const FIELDS = [
  { label: 'Units imported', value: '64 kWh', delay: '0.5s' },
  { label: 'Units exported', value: '182 kWh', delay: '1.1s' },
  { label: 'Billing period', value: 'Oct 12 – Nov 11', delay: '1.7s' },
]

export function BillScanCard() {
  return (
    <div className="w-[236px] rounded-[16px] border border-line bg-surface/90 p-3 shadow-[0_24px_60px_-20px_rgba(0,0,0,0.75),0_0_0_1px_rgba(255,199,44,0.08)] backdrop-blur-md">
      <div className="flex items-center gap-2.5">
        <span className="grid size-8 place-items-center rounded-[9px] bg-danger/15 font-mono text-[9px] font-bold text-danger">
          PDF
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-mono text-[11px] text-ink">electricity-bill-nov.pdf</p>
          <p className="text-[10px] text-mute">MSEDCL · 2 pages · 184 KB</p>
        </div>
        <span className="flex items-center gap-1 rounded-full bg-success/12 px-2 py-0.5 text-[9px] font-medium text-success">
          <span className="size-1 animate-pulse rounded-full bg-success" />
          Reading
        </span>
      </div>

      <div className="relative mt-3 overflow-hidden rounded-[10px] border border-line bg-[linear-gradient(180deg,rgba(255,255,255,0.05),rgba(255,255,255,0.015))] px-3 py-2.5">
        <div className="mb-2 flex items-center justify-between">
          <span className="h-1.5 w-16 rounded-full bg-ink/25" />
          <span className="h-1.5 w-8 rounded-full bg-ink/15" />
        </div>
        <ul className="flex flex-col gap-1">
          {FIELDS.map((field) => (
            <li
              key={field.label}
              className="flex items-center justify-between rounded-[6px] border px-1.5 py-1"
              style={{ animation: `field-hit 2.6s ${field.delay} ease-in-out infinite` }}
            >
              <span className="text-[9px] text-ink-2">{field.label}</span>
              <span className="font-mono text-[9px] text-ink">{field.value}</span>
            </li>
          ))}
        </ul>
        <div className="mt-2 flex gap-1.5">
          <span className="h-1 w-1/2 rounded-full bg-ink/10" />
          <span className="h-1 w-1/4 rounded-full bg-ink/10" />
        </div>
        <span
          aria-hidden
          className="pointer-events-none absolute inset-x-0 h-8 -translate-y-full bg-[linear-gradient(180deg,transparent,rgba(255,199,44,0.18))]"
          style={{ animation: 'scan-line 2.6s linear infinite' }}
        />
        <span
          aria-hidden
          className="pointer-events-none absolute inset-x-0 h-[2px] bg-[linear-gradient(90deg,transparent,#FFC72C,#FF6A13,transparent)] shadow-[0_0_12px_rgba(255,170,40,0.9)]"
          style={{ animation: 'scan-line 2.6s linear infinite' }}
        />
      </div>

      <div className="mt-3">
        <div className="mb-1.5 flex justify-between text-[10px]">
          <span className="text-mute">Extracting fields</span>
          <span className="font-mono text-accent-ink">3 found</span>
        </div>
        <div className="h-1 overflow-hidden rounded-full bg-surface-2">
          <div
            className="h-full rounded-full bg-sunrise"
            style={{ animation: 'read-progress 2.6s ease-out infinite' }}
          />
        </div>
      </div>
    </div>
  )
}
