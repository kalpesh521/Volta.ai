import { useMemo, type ReactNode, type RefObject } from 'react'
import {
  BatteryIcon,
  CheckIcon,
  ChartIcon,
  FileIcon,
  LockIcon,
  PowerIcon,
  SparkleIcon,
  SunIcon,
} from '@/components/ui/icons'
import { sceneContent, storyCardsContent, type ApplianceKey, type Channel } from '@/content/landing'
import { cn } from '@/lib/cn'
import { BillScanCard } from './BillScanCard'
import type { LabelRegistry, LabelSide } from './labels'
import type { SceneParams } from './sceneTimeline'
import { CONNECTOR_NODE_ANGLES, HERO_CHIPS, linkedToSideHouse } from './sceneData'

/** `when` is a clock time; critical appliances show the localized "locked" label instead. */
const APPLIANCE_CHIPS: readonly { key: ApplianceKey; when: string | null; critical: boolean }[] = [
  { key: 'geyser', when: '12:30', critical: false },
  { key: 'washer', when: '10:00', critical: false },
  { key: 'ev', when: '11:00', critical: false },
  { key: 'fridge', when: null, critical: true },
]

type LabelDef = {
  id: string
  visibility: (p: SceneParams) => number
  content: ReactNode
  desktopOnly?: boolean
  side?: LabelSide
}

/** A source's name goes on the outer side of its dot, so the names spread with the fan instead of stacking. */
const sideForAngle = (degrees: number): LabelSide =>
  degrees > 104 ? 'left' : degrees < 76 ? 'right' : 'above'

const mono = 'font-mono text-[11px] whitespace-nowrap'
const chip =
  'block rounded-full border border-line bg-chip px-3 py-1.5 text-[12px] whitespace-nowrap text-ink backdrop-blur-md'

function CheckChip({ label }: { label: string }) {
  return (
    <span className="flex items-center gap-1.5 rounded-full border border-success/40 bg-chip px-3 py-1 text-[12px] whitespace-nowrap text-ink backdrop-blur-md">
      <CheckIcon size={12} className="text-success-ink" />
      {label}
    </span>
  )
}

/** Icons for `sceneContent.aiApps.sources`, in the same order. */
const MCP_SOURCE_ICONS = [SunIcon, BatteryIcon, FileIcon, ChartIcon, PowerIcon]

type SceneCopy = typeof sceneContent

/** Builds the overlay labels from the scene copy. */
const buildLabels = (t: SceneCopy, channels: readonly Channel[]): readonly LabelDef[] => [
  ...HERO_CHIPS.map((c, i) => ({
    id: `hero-${c.key}`,
    visibility: (p: SceneParams) => p.arc * 2 - 1 - i * 0.2,
    desktopOnly: c.key === 'forecast',
    content: (
      <span className="flex items-center gap-2 rounded-full border border-line bg-chip px-3 py-1.5 whitespace-nowrap shadow-card backdrop-blur-md">
        <span className={`size-1.5 rounded-full ${c.dot}`} />
        <span className="text-[11px] text-ink-2">{t.heroChips[c.key]}</span>
        <span className="font-mono text-[12px] text-ink">{c.value}</span>
      </span>
    ),
  })),
  ...[...t.connectors.brands, t.connectors.webhook].map((name, i, all) => ({
    id: `connector-${i}`,
    desktopOnly: true,
    side: sideForAngle(CONNECTOR_NODE_ANGLES[i]!),
    visibility: (p: SceneParams) => p.connect * 2.2 - 1.2 - i * 0.08,
    content: (
      <span
        className={cn(
          'flex items-center gap-1.5 rounded-full border bg-chip px-2.5 py-1 font-mono text-[11px] whitespace-nowrap text-ink backdrop-blur-md',
          i === all.length - 1 ? 'border-dashed border-volta/50' : 'border-line',
        )}
      >
        <span className={cn('size-1.5 rounded-full', i === all.length - 1 ? 'bg-volta' : 'bg-solar')} />
        {name}
      </span>
    ),
  })),
  {
    id: 'connector-hub',
    visibility: (p) => p.connect * 1.6 - 0.6,
    content: <p className={cn(mono, 'text-mute')}>{t.connectors.hub}</p>,
  },
  {
    id: 'twin-label',
    visibility: (p) => p.twin * 1.6 - 0.6,
    content: <p className={cn(mono, 'text-mute')}>{t.twinLabel}</p>,
  },
  {
    id: 'home-label',
    visibility: (p) => p.twin * linkedToSideHouse(p.houseX) * 1.6 - 0.6 - p.docs,
    content: <p className={cn(mono, 'text-mute')}>{t.homeLabel}</p>,
  },
  {
    id: 'battery-percent',
    desktopOnly: true,
    visibility: (p) => p.battery * 1.6 - 0.5,
    content: (
      <div className="text-right">
        <p className="font-display text-[44px] leading-none font-medium text-volta-ink tabular">86%</p>
        <p className={cn(mono, 'mt-1 text-mute')}>{t.charging}</p>
      </div>
    ),
  },
  {
    id: 'battery-reserve',
    desktopOnly: true,
    visibility: (p) => p.battery * 1.6 - 0.5,
    content: <p className={cn(mono, 'text-ink-2')}>{t.reserve}</p>,
  },
  ...t.prompts.map((prompt, i) => ({
    id: `prompt-${i}`,
    visibility: (p: SceneParams) => p.orb * 1.6 - 0.5 - i * 0.15 - p.apps * 2,
    desktopOnly: i > 0,
    content: <span className={chip}>{prompt}</span>,
  })),
  { id: 'bill-scan', desktopOnly: true, visibility: (p) => p.docs * 1.6 - 0.5, content: <BillScanCard /> },
  ...APPLIANCE_CHIPS.map((a, i) => ({
    id: `appliance-${a.key}`,
    desktopOnly: true,
    visibility: (p: SceneParams) => p.explode * 2.2 - 1.2 - i * 0.08,
    content: (
      <span
        className={cn(
          'flex items-center gap-1.5 rounded-full border bg-chip px-2.5 py-1 text-[11px] whitespace-nowrap backdrop-blur-md',
          a.critical ? 'border-volta/50 text-ink' : 'border-solar/40 text-ink',
        )}
      >
        <span className={cn('size-1.5 rounded-full', a.critical ? 'bg-volta' : 'bg-solar')} />
        {t.appliances[a.key]}
        <span className={cn('font-mono', a.critical ? 'text-volta-ink' : 'text-accent-ink')}>
          {a.when ?? t.locked}
        </span>
      </span>
    ),
  })),
  { id: 'hex-safety', visibility: (p) => p.hex * 1.6 - 0.5, content: <CheckChip label={t.safetyCheck} /> },
  {
    id: 'hex-conflict',
    visibility: (p) => p.hex * 1.6 - 0.7,
    content: <CheckChip label={t.conflictCheck} />,
  },
  {
    id: 'apps-ask',
    side: 'above',
    visibility: (p) => p.apps * 1.6 - 0.5,
    content: (
      <span className="block rounded-[14px] rounded-br-[4px] bg-sunrise px-3 py-1.5 text-[12px] font-medium whitespace-nowrap text-obsidian shadow-[0_0_24px_-6px_rgba(255,106,19,0.8)]">
        {t.aiApps.ask}
      </span>
    ),
  },
  ...t.aiApps.sources.map((name, i, all) => {
    const gated = i === all.length - 1
    const Icon = MCP_SOURCE_ICONS[i] ?? SunIcon
    return {
      id: `mcp-source-${i}`,
      desktopOnly: true,
      side: 'above' as const,
      visibility: (p: SceneParams) => p.apps * 1.8 - 0.6 - i * 0.08,
      content: (
        <span
          className={cn(
            'flex items-center gap-1.5 rounded-full border bg-chip px-2.5 py-1 text-[11px] whitespace-nowrap text-ink backdrop-blur-md',
            gated ? 'border-volta/50' : 'border-solar/35',
          )}
        >
          <Icon size={12} className={gated ? 'text-volta-ink' : 'text-solar-ink'} />
          {name}
        </span>
      ),
    }
  }),
  {
    id: 'mcp-hub',
    visibility: (p) => p.apps * 1.6 - 0.4,
    content: (
      <span className="flex items-center gap-2 rounded-full border border-[#7FE7FF]/50 bg-chip px-3 py-1 whitespace-nowrap backdrop-blur-md shadow-[0_0_24px_-6px_rgba(127,231,255,0.7)]">
        <span className="font-display text-[13px] font-semibold tracking-[0.08em] text-ink">
          {t.aiApps.hub}
        </span>
        <span className="font-mono text-[10px] text-mute">{t.aiApps.hubNote}</span>
      </span>
    ),
  },
  {
    id: 'mcp-agent',
    desktopOnly: true,
    visibility: (p) => p.apps * 1.6 - 0.6,
    content: (
      <span className="flex items-center gap-1.5 rounded-full border border-[#7FE7FF]/50 bg-chip px-2.5 py-1 text-[11px] whitespace-nowrap text-ink backdrop-blur-md">
        <SparkleIcon size={12} className="text-[#7FE7FF]" />
        {t.aiApps.agent}
      </span>
    ),
  },
  {
    id: 'apps-waits',
    desktopOnly: true,
    side: 'right',
    visibility: (p) => p.apps * 1.6 - 0.7,
    content: (
      <span className="flex items-center gap-1.5 rounded-full border border-volta/50 bg-chip px-3 py-1 text-[12px] whitespace-nowrap text-ink backdrop-blur-md">
        <LockIcon size={12} className="text-volta-ink" />
        {t.aiApps.waits}
      </span>
    ),
  },
  {
    id: 'grid-cut',
    visibility: (p) => p.gridDown * 1.5 - 0.4,
    content: <span className="block text-[22px] leading-none font-semibold text-danger-ink">✕</span>,
  },
  {
    id: 'savings-bills',
    visibility: (p) => p.rupees * 1.5 - 0.4,
    content: (
      <div className="relative h-[200px] w-[240px]">
        <div className="absolute top-0 left-0 h-[190px] w-[150px] rounded-[10px] border border-dashed border-line-strong p-3 opacity-70">
          <div className="h-2 w-3/4 rounded bg-ink/15" />
          <div className="mt-3 space-y-1.5">
            {[100, 85, 92, 70, 80].map((w) => (
              <div key={w} className="h-px bg-line-strong" style={{ width: `${w}%` }} />
            ))}
          </div>
          <p className="absolute right-3 bottom-3 font-mono text-[12px] text-mute line-through">₹3,120</p>
          <span className={cn(mono, 'absolute -bottom-6 left-1 text-[10px] text-mute')}>{t.before}</span>
        </div>
        <span aria-hidden className="absolute top-[96px] left-[150px] text-[18px] text-accent-ink">
          →
        </span>
        <div className="absolute right-0 bottom-2 h-[130px] w-[100px] rounded-[10px] border border-solar bg-surface/90 p-2.5 shadow-[0_0_40px_rgba(255,199,44,0.35)]">
          <div className="h-2 w-full rounded bg-surface-2" />
          <div className="mt-3 space-y-1.5">
            <div className="h-px w-full bg-line-strong" />
            <div className="h-px w-4/5 bg-line-strong" />
            <div className="h-px w-3/5 bg-line-strong" />
          </div>
          <div className="absolute inset-x-2.5 bottom-2.5 h-3 rounded bg-sunrise" />
          <span className={cn(mono, 'absolute -bottom-6 left-0 text-[10px] text-accent-ink')}>
            {t.withVolta}
          </span>
        </div>
      </div>
    ),
  },
  {
    id: 'devices-channels',
    desktopOnly: true,
    visibility: (p) => p.devices * 1.6 - 0.6,
    content: (
      <ul className="flex gap-2">
        {channels.map(({ name, live }, i) => (
          <li
            key={i}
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
  const t = sceneContent
  const channels = storyCardsContent.channels.items
  const labels = useMemo(() => buildLabels(t, channels), [t, channels])
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
      {labels.map(({ id, visibility, content, desktopOnly, side }) => (
        <div
          key={id}
          className={cn('absolute top-0 left-0 will-change-transform', desktopOnly && 'max-xl:hidden')}
          style={{ opacity: 0, visibility: 'hidden' }}
          ref={(element) => {
            if (!element) return
            registryRef.current.slots.set(id, { element, visibility, side })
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
