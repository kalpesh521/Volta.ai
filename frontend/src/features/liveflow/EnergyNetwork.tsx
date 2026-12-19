import { useReducedMotion } from 'motion/react'
import {
  describeNetworkParts,
  flowDurationS,
  flowStrokeWidth,
  type NetworkModel,
} from '@/features/energy/flowView'
import { NOT_REPORTED } from '@/features/energy/reported'
import { BATTERY_STATE_LABEL, formatKw } from '@/features/energy/systemView'
import { cn } from '@/lib/cn'

/**
 * Hub model: every part exchanges power with the inverter in the middle. A line is only animated when power actually
 * flows (≥ FLOW_EPSILON_KW, already applied by networkModel); its thickness follows the power and a chevron shows the
 * direction even with reduced motion. The drawing is decorative for assistive tech: its text alternative is the
 * visually hidden "Right now" list in the figure caption (the same sentences the diagram shows).
 */

const W = 360
const H = 352
const HUB = { x: 180, y: 170 }
const R = 30
const POS = {
  solar: { x: 180, y: 46 },
  battery: { x: 180, y: 300 },
  grid: { x: 50, y: 170 },
  home: { x: 310, y: 170 },
}

// Colour classes (stroke/fill use currentColor) so light and dark themes keep contrast.
const TONE = {
  solar: 'text-[#d39b00] dark:text-solar-ink',
  battery: 'text-volta-ink',
  grid: 'text-steel dark:text-silver',
  home: 'text-ink',
  outage: 'text-danger-ink',
}

const ICONS = {
  solar:
    'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  home: 'M3 11 12 4l9 7M5 10v10h14V10M10 20v-5h4v5',
  battery: 'M3 8h16v8H3zM21 11v2M7 11v2M11 11v2',
  grid: 'M12 3v18M7 21l5-18 5 18M8 8h8M6.5 13h11',
}

type Point = { x: number; y: number }

function edge(from: Point, to: Point, inset: number): Point {
  const dx = to.x - from.x
  const dy = to.y - from.y
  const len = Math.hypot(dx, dy) || 1
  return { x: from.x + (dx / len) * inset, y: from.y + (dy / len) * inset }
}

function FlowLine({
  from,
  to,
  kw,
  ratedKw,
  tone,
  active,
  reduced,
  broken,
}: {
  /** Source of the power (the line is drawn source → target). */
  from: Point
  to: Point
  kw: number
  ratedKw: number
  tone: string
  active: boolean
  reduced: boolean
  broken?: boolean
}) {
  const fromInset = from === HUB ? 12 : R + 9
  const toInset = to === HUB ? 12 : R + 9
  const a = edge(from, to, fromInset)
  const b = edge(to, from, toInset)
  const d = `M${a.x.toFixed(1)} ${a.y.toFixed(1)} L${b.x.toFixed(1)} ${b.y.toFixed(1)}`
  const width = flowStrokeWidth(kw, ratedKw)
  const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
  const angle = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI
  const duration = flowDurationS(kw, ratedKw)
  return (
    <g className={tone}>
      <path
        d={d}
        stroke="currentColor"
        strokeWidth={broken ? 1.5 : 1.25}
        strokeOpacity={broken ? 0.7 : 0.18}
        strokeDasharray={broken ? '3 5' : undefined}
        fill="none"
      />
      {active && (
        <>
          <path d={d} stroke="currentColor" strokeWidth={width} strokeOpacity="0.28" fill="none" />
          <path
            d={d}
            stroke="currentColor"
            strokeWidth={width}
            strokeLinecap="round"
            strokeDasharray="1 11"
            fill="none"
          >
            {!reduced && (
              <animate
                attributeName="stroke-dashoffset"
                from="12"
                to="0"
                dur={`${duration / 3}s`}
                repeatCount="indefinite"
              />
            )}
          </path>
          <path
            d="M-4 -5 L3 0 L-4 5"
            transform={`translate(${mid.x.toFixed(1)} ${mid.y.toFixed(1)}) rotate(${angle.toFixed(1)})`}
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            fill="none"
            className="drop-shadow-sm"
          />
        </>
      )}
    </g>
  )
}

function NodeCircle({
  at,
  icon,
  tone,
  dim,
  dashed,
}: {
  at: Point
  icon: keyof typeof ICONS
  tone: string
  dim?: boolean
  dashed?: boolean
}) {
  return (
    <g transform={`translate(${at.x} ${at.y})`} className={tone} opacity={dim ? 0.55 : 1}>
      <circle r={R + 7} fill="currentColor" opacity="0.07" />
      <circle
        r={R}
        fill="var(--color-surface)"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeDasharray={dashed ? '3 4' : undefined}
      />
      <path
        d={ICONS[icon]}
        transform="translate(-12 -12)"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </g>
  )
}

/** The inverter does not report the battery level: a faint dashed ring, never an empty (0%) one. */
function UnknownSocRing({ at }: { at: Point }) {
  return (
    <g transform={`translate(${at.x} ${at.y})`}>
      <title>{`Battery level: ${NOT_REPORTED.toLowerCase()}`}</title>
      <circle
        r={R + 6}
        fill="none"
        stroke="currentColor"
        className="text-ink"
        strokeOpacity="0.25"
        strokeWidth="2"
        strokeDasharray="3 5"
      />
    </g>
  )
}

/** SoC ring around the battery node with a tick at the reserve level (clockwise from the top). */
function SocRing({ at, soc, reservePct }: { at: Point; soc: number; reservePct: number | null }) {
  const r = R + 6
  const c = 2 * Math.PI * r
  const pct = Math.max(0, Math.min(100, soc))
  const tickAngle = reservePct !== null ? (reservePct / 100) * 2 * Math.PI - Math.PI / 2 : null
  return (
    <g transform={`translate(${at.x} ${at.y})`}>
      <circle
        r={r}
        fill="none"
        stroke="currentColor"
        className="text-ink"
        strokeOpacity="0.1"
        strokeWidth="4"
      />
      <circle
        r={r}
        fill="none"
        stroke="currentColor"
        className={pct <= (reservePct ?? 0) ? 'text-danger-ink' : 'text-volta-ink'}
        strokeWidth="4"
        strokeLinecap="round"
        strokeDasharray={`${(pct / 100) * c} ${c}`}
        transform="rotate(-90)"
      />
      {tickAngle !== null && (
        <line
          x1={Math.cos(tickAngle) * (r - 5)}
          y1={Math.sin(tickAngle) * (r - 5)}
          x2={Math.cos(tickAngle) * (r + 5)}
          y2={Math.sin(tickAngle) * (r + 5)}
          stroke="currentColor"
          className="text-ink"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
      )}
    </g>
  )
}

function Caption({
  x,
  y,
  anchor = 'middle',
  label,
  value,
  sub,
  sub2,
  valueClass,
}: {
  x: number
  y: number
  anchor?: 'start' | 'middle'
  label: string
  value: string
  sub?: string
  sub2?: string
  valueClass?: string
}) {
  return (
    <g>
      <text
        x={x}
        y={y}
        textAnchor={anchor}
        className="fill-mute text-[10px] uppercase"
        letterSpacing="0.08em"
      >
        {label}
      </text>
      <text x={x} y={y + 17} textAnchor={anchor} className={cn('fill-ink font-mono text-[13px]', valueClass)}>
        {value}
      </text>
      {sub && (
        <text x={x} y={y + 32} textAnchor={anchor} className="fill-mute font-mono text-[10.5px]">
          {sub}
        </text>
      )}
      {sub2 && (
        <text x={x} y={y + 46} textAnchor={anchor} className="fill-mute font-mono text-[10.5px]">
          {sub2}
        </text>
      )}
    </g>
  )
}

export function EnergyNetwork({
  model,
  socPercent,
  reservePercent,
  solarPercent,
  ratedKw,
}: {
  model: NetworkModel
  socPercent: number | null
  reservePercent: number | null
  solarPercent: number | null
  /** Rough full-scale for line thickness (inverter or array size). */
  ratedKw: number
}) {
  const reduced = useReducedMotion() ?? false
  const { battery, grid } = model
  const gridLive = grid && grid.state !== 'not_connected'
  const outage = grid?.state === 'outage'
  const description = describeNetworkParts(model)

  // Short lines: the SVG is ~320 px wide on a phone, so kW and the words go on separate lines.
  const gridValue = grid
    ? {
        importing: formatKw(grid.powerKw),
        exporting: formatKw(grid.powerKw),
        idle: 'Idle',
        outage: 'Outage',
        not_connected: 'Off',
      }[grid.state]
    : ''
  const gridSub = grid
    ? {
        importing: 'importing',
        exporting: 'exporting',
        idle: 'no flow',
        outage: 'no supply',
        not_connected: 'not connected',
      }[grid.state]
    : ''

  return (
    <figure className="m-0">
      <figcaption className="sr-only">
        <h3>Right now</h3>
        <ul>
          {description.map((line) => (
            <li key={line.part}>{line.text}</li>
          ))}
        </ul>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="mx-auto block w-full max-w-[440px]" aria-hidden focusable="false">

        {/* Lines first so nodes sit on top. */}
        <FlowLine
          from={POS.solar}
          to={HUB}
          kw={model.solarKw}
          ratedKw={ratedKw}
          tone={TONE.solar}
          active={model.solarKw > 0}
          reduced={reduced}
        />
        <FlowLine
          from={HUB}
          to={POS.home}
          kw={model.homeKw}
          ratedKw={ratedKw}
          tone={TONE.home}
          active={model.homeKw > 0}
          reduced={reduced}
        />
        {battery && (
          <FlowLine
            from={battery.state === 'discharging' ? POS.battery : HUB}
            to={battery.state === 'discharging' ? HUB : POS.battery}
            kw={battery.powerKw}
            ratedKw={ratedKw}
            tone={TONE.battery}
            active={battery.state !== 'idle'}
            reduced={reduced}
          />
        )}
        {gridLive && (
          <FlowLine
            from={grid.state === 'exporting' ? HUB : POS.grid}
            to={grid.state === 'exporting' ? POS.grid : HUB}
            kw={grid.powerKw}
            ratedKw={ratedKw}
            tone={outage ? TONE.outage : TONE.grid}
            active={grid.state === 'importing' || grid.state === 'exporting'}
            reduced={reduced}
            broken={outage}
          />
        )}

        {/* Inverter hub */}
        <g transform={`translate(${HUB.x} ${HUB.y})`} className="text-ink">
          <circle
            r="10"
            fill="var(--color-surface)"
            stroke="currentColor"
            strokeOpacity="0.35"
            strokeWidth="1.5"
          />
          <circle r="3" fill="currentColor" opacity="0.5" />
        </g>

        {/* Solar */}
        <NodeCircle at={POS.solar} icon="solar" tone={TONE.solar} dim={model.solarKw === 0} />
        <Caption
          x={POS.solar.x + R + 16}
          y={POS.solar.y - 12}
          anchor="start"
          label="Solar"
          value={model.solarKw > 0 ? formatKw(model.solarKw) : 'Idle'}
          sub={
            model.solarKw === 0
              ? 'not producing'
              : solarPercent !== null
                ? `${Math.round(solarPercent)}% of array`
                : undefined
          }
          sub2={model.curtailedKw > 0 ? `${formatKw(model.curtailedKw)} held back` : undefined}
        />

        {/* Home */}
        <NodeCircle at={POS.home} icon="home" tone={TONE.home} />
        <Caption
          x={POS.home.x}
          y={POS.home.y + R + 22}
          label="Home"
          value={formatKw(model.homeKw)}
          sub="using now"
        />

        {/* Battery */}
        {battery && (
          <>
            {socPercent !== null ? (
              <SocRing at={POS.battery} soc={socPercent} reservePct={reservePercent} />
            ) : (
              <UnknownSocRing at={POS.battery} />
            )}
            <NodeCircle at={POS.battery} icon="battery" tone={TONE.battery} dim={battery.state === 'idle'} />
            <Caption
              x={POS.battery.x + R + 18}
              y={POS.battery.y - 20}
              anchor="start"
              label={socPercent !== null ? `Battery · ${Math.round(socPercent)}%` : 'Battery'}
              value={battery.state === 'idle' ? 'Idle' : formatKw(battery.powerKw)}
              sub={BATTERY_STATE_LABEL[battery.state].toLowerCase()}
              sub2={
                model.gridToBatteryKw > 0
                  ? `${formatKw(model.gridToBatteryKw)} from grid`
                  : reservePercent !== null
                    ? `reserve ${Math.round(reservePercent)}%`
                    : undefined
              }
            />
          </>
        )}

        {/* Grid: hidden line for off-grid homes, a clearly labelled ghost node instead of "0.00 kW idle";
            nothing at all when the system type is unknown. */}
        {grid ? (
          <>
            <NodeCircle
              at={POS.grid}
              icon="grid"
              tone={outage ? TONE.outage : TONE.grid}
              dim={grid.state === 'idle' || grid.state === 'not_connected'}
              dashed={outage || grid.state === 'not_connected'}
            />
            <Caption
              x={POS.grid.x}
              y={POS.grid.y + R + 22}
              label="Grid"
              value={gridValue}
              sub={gridSub}
              valueClass={outage ? 'fill-danger' : undefined}
            />
          </>
        ) : model.kind === 'off_grid' ? (
          <>
            <NodeCircle at={POS.grid} icon="grid" tone={TONE.grid} dim dashed />
            <Caption x={POS.grid.x} y={POS.grid.y + R + 22} label="Grid" value="None" sub="off-grid" />
          </>
        ) : null}
      </svg>
    </figure>
  )
}
