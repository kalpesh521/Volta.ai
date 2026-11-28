import type { ReactNode } from 'react'
import { CheckIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import type { RefObject } from 'react'
import type { LabelRegistry } from './labels'
import type { SceneParams } from './sceneTimeline'
import { HERO_CHIPS, linkedToSideHouse, SURYAA_PROMPTS } from './sceneData'

type LabelDef = { id: string; visibility: (p: SceneParams) => number; content: ReactNode }

const mono = 'font-mono text-[11px] whitespace-nowrap'
const chip =
  'block rounded-full border border-line bg-chip px-3 py-1.5 text-[12px] whitespace-nowrap text-ink backdrop-blur-md'

const CHANNELS = [
  { name: 'Web', live: true },
  { name: 'Mobile', live: true },
  { name: 'Email', live: true },
  { name: 'WhatsApp · soon', live: false },
] as const

function CheckChip({ label }: { label: string }) {
  return (
    <span className="flex items-center gap-1.5 rounded-full border border-success/40 bg-chip px-3 py-1 text-[12px] whitespace-nowrap text-ink backdrop-blur-md">
      <CheckIcon size={12} className="text-success" />
      {label}
    </span>
  )
}

const LABELS: readonly LabelDef[] = [
  ...HERO_CHIPS.map((c, i) => ({
    id: `hero-${c.key}`,
    visibility: (p: SceneParams) => p.arc * 1.4 - i * 0.2,
    content: (
      <span className="flex items-center gap-2 rounded-full border border-line bg-chip px-3 py-1.5 whitespace-nowrap shadow-card backdrop-blur-md">
        <span className={`size-1.5 rounded-full ${c.dot}`} />
        <span className="text-[11px] text-ink-2">{c.label}</span>
        <span className="font-mono text-[12px] text-ink">{c.value}</span>
      </span>
    ),
  })),
  {
    id: 'twin-label',
    visibility: (p) => p.twin * 1.6 - 0.6,
    content: <p className={cn(mono, 'text-mute')}>Your digital twin</p>,
  },
  {
    id: 'home-label',
    visibility: (p) => p.twin * linkedToSideHouse(p.houseX) * 1.6 - 0.6 - p.docs,
    content: <p className={cn(mono, 'text-mute')}>Your home</p>,
  },
  {
    id: 'battery-percent',
    visibility: (p) => p.battery * 1.6 - 0.5,
    content: (
      <div className="text-right">
        <p className="font-display text-[44px] leading-none font-medium text-volta tabular">86%</p>
        <p className={cn(mono, 'mt-1 text-mute')}>charging +1.2 kW</p>
      </div>
    ),
  },
  {
    id: 'battery-reserve',
    visibility: (p) => p.battery * 1.6 - 0.5,
    content: <p className={cn(mono, 'text-ink-2')}>20% reserve</p>,
  },
  ...SURYAA_PROMPTS.map((prompt, i) => ({
    id: `prompt-${i}`,
    visibility: (p: SceneParams) => p.orb * 1.6 - 0.5 - i * 0.15,
    content: <span className={chip}>{prompt.text}</span>,
  })),
  { id: 'hex-safety', visibility: (p) => p.hex * 1.6 - 0.5, content: <CheckChip label="Safety check" /> },
  { id: 'hex-conflict', visibility: (p) => p.hex * 1.6 - 0.7, content: <CheckChip label="Conflict check" /> },
  {
    id: 'grid-cut',
    visibility: (p) => p.gridDown * 1.5 - 0.4,
    content: <span className="block text-[22px] leading-none font-semibold text-danger">✕</span>,
  },
  {
    id: 'savings-bills',
    visibility: (p) => p.rupees * 1.5 - 0.4,
    content: (
      <div className="relative h-[200px] w-[240px]">
        <div className="absolute top-0 left-0 h-[190px] w-[150px] rounded-[10px] border border-dashed border-line-strong">
          <span className={cn(mono, 'absolute -bottom-6 left-1 text-[10px] text-mute')}>Before</span>
        </div>
        <div className="absolute right-0 bottom-2 h-[130px] w-[100px] rounded-[10px] border border-solar bg-surface/90 p-2.5 shadow-[0_0_40px_rgba(255,199,44,0.35)]">
          <div className="h-2 w-full rounded bg-surface-2" />
          <div className="mt-3 space-y-1.5">
            <div className="h-px w-full bg-line-strong" />
            <div className="h-px w-4/5 bg-line-strong" />
            <div className="h-px w-3/5 bg-line-strong" />
          </div>
          <div className="absolute inset-x-2.5 bottom-2.5 h-3 rounded bg-sunrise" />
          <span className={cn(mono, 'absolute -bottom-6 left-0 text-[10px] text-accent-ink')}>
            With Volta
          </span>
        </div>
      </div>
    ),
  },
  {
    id: 'tablet-best-day',
    visibility: (p) => p.tablet * 1.6 - 0.6,
    content: <p className={cn(mono, 'text-mute')}>Best day: Tuesday, 24.6 kWh</p>,
  },
  {
    id: 'devices-channels',
    visibility: (p) => p.devices * 1.6 - 0.6,
    content: (
      <ul className="flex gap-2">
        {CHANNELS.map(({ name, live }) => (
          <li
            key={name}
            className={cn(
              'rounded-full px-3 py-1 text-[11px] font-medium whitespace-nowrap',
              live ? 'bg-sunrise text-obsidian' : 'border border-line-strong text-mute',
            )}
          >
            {name}
          </li>
        ))}
      </ul>
    ),
  },
]

export function SceneOverlay({ registryRef }: { registryRef: RefObject<LabelRegistry> }) {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
      {LABELS.map(({ id, visibility, content }) => (
        <div
          key={id}
          className="absolute top-0 left-0 will-change-transform"
          style={{ opacity: 0, visibility: 'hidden' }}
          ref={(element) => {
            if (!element) return
            registryRef.current.slots.set(id, { element, visibility })
            return () => {
              registryRef.current.slots.delete(id)
            }
          }}
        >
          {content}
        </div>
      ))}
    </div>
  )
}
