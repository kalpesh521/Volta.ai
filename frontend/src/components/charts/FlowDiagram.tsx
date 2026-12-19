import { useReducedMotion } from 'motion/react'
import type { LiveEnergy } from '@/api/endpoints/energy'
import { isReported, percentOrDash } from '@/features/energy/reported'
import { formatNumber } from '@/lib/format'

type Node = {
  key: string
  label: string
  x: number
  color: string
  value: string
  caption?: string
  active: boolean
}
type Link = { from: number; to: number; color: string; reverse: boolean; active: boolean; speed: number }

const ICONS: Record<string, string> = {
  solar:
    'M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10ZM12 1v3M12 20v3M1 12h3M20 12h3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1',
  home: 'M3 11 12 4l9 7M5 10v10h14V10',
  battery: 'M7 5h10v16H7zM10 2h4v3',
  grid: 'M12 3v18M7 21l5-18 5 18M8 8h8M6.5 13h11',
}

const Y = 70
const PARTICLES = [0, 0.33, 0.66]

const speedFor = (kw: number) => Math.max(0.8, 2.6 - Math.min(2, Math.abs(kw)) * 0.8)

export function FlowDiagram({ live, compact = false }: { live: LiveEnergy | undefined; compact?: boolean }) {
  const reduced = useReducedMotion()
  const solar = live?.solar.power_kw ?? 0
  const home = live?.load.power_kw ?? 0
  const charge = (live?.battery.charge_power_kw ?? 0) - (live?.battery.discharge_power_kw ?? 0)
  const grid = (live?.grid.import_power_kw ?? 0) - (live?.grid.export_power_kw ?? 0)
  // null = not reported by the inverter: no fill and a dash, never an empty battery.
  const soc = live && isReported(live.battery.soc_percent) ? live.battery.soc_percent : null
  const on = (kw: number) => Math.abs(kw) > 0.02

  const nodes: Node[] = [
    {
      key: 'solar',
      label: 'Solar',
      x: 60,
      color: '#FFC72C',
      value: `${formatNumber(solar, 2)} kW`,
      active: on(solar),
    },
    {
      key: 'home',
      label: 'Home',
      x: 200,
      color: 'var(--color-ink)',
      value: `${formatNumber(home, 2)} kW`,
      active: on(home),
    },
    {
      key: 'battery',
      label: 'Battery',
      x: 340,
      color: '#FF6A13',
      value: `${charge >= 0 ? '+' : ''}${formatNumber(charge, 2)} kW`,
      caption: live ? percentOrDash(soc) : undefined,
      active: on(charge),
    },
    {
      key: 'grid',
      label: 'Grid',
      x: 470,
      color: '#C7CBD1',
      value: `${grid >= 0 ? '' : '−'}${formatNumber(Math.abs(grid), 2)} kW`,
      caption: grid < -0.02 ? 'export' : grid > 0.02 ? 'import' : 'idle',
      active: on(grid),
    },
  ]
  const links: Link[] = [
    { from: 0, to: 1, color: '#FFC72C', reverse: false, active: on(solar), speed: speedFor(solar) },
    { from: 1, to: 2, color: '#FF6A13', reverse: charge < 0, active: on(charge), speed: speedFor(charge) },
    { from: 2, to: 3, color: '#C7CBD1', reverse: grid > 0, active: on(grid), speed: speedFor(grid) },
  ]
  const r = compact ? 22 : 28

  return (
    <svg
      viewBox="0 0 530 170"
      className="w-full"
      role="img"
      aria-label={`Solar ${solar} kW, home ${home} kW, battery ${charge} kW, grid ${grid} kW`}
    >
      <defs>
        <filter id="flow-glow" x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="2.2" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      {links.map((link) => {
        const x1 = nodes[link.from]!.x + r + 6
        const x2 = nodes[link.to]!.x - r - 6
        const path = link.reverse ? `M${x2} ${Y} L${x1} ${Y}` : `M${x1} ${Y} L${x2} ${Y}`
        return (
          <g key={`${link.from}-${link.to}`}>
            <line
              x1={x1}
              x2={x2}
              y1={Y}
              y2={Y}
              stroke={link.color}
              strokeWidth="2"
              strokeDasharray="4 7"
              opacity={link.active ? 0.45 : 0.18}
            />
            {link.active &&
              !reduced &&
              PARTICLES.map((offset) => (
                <circle key={offset} r="3" fill={link.color} filter="url(#flow-glow)">
                  <animateMotion
                    dur={`${link.speed}s`}
                    begin={`${offset * link.speed}s`}
                    repeatCount="indefinite"
                    path={path}
                  />
                  <animate
                    attributeName="opacity"
                    values="0;1;1;0"
                    keyTimes="0;0.15;0.85;1"
                    dur={`${link.speed}s`}
                    begin={`${offset * link.speed}s`}
                    repeatCount="indefinite"
                  />
                </circle>
              ))}
          </g>
        )
      })}

      {nodes.map((node) => (
        <g key={node.key} transform={`translate(${node.x} ${Y})`}>
          <circle r={r + 8} fill={node.color} opacity="0.07">
            {node.active && !reduced && (
              <animate
                attributeName="r"
                values={`${r + 5};${r + 11};${r + 5}`}
                dur="3s"
                repeatCount="indefinite"
              />
            )}
          </circle>
          <circle
            r={r}
            fill="var(--color-surface)"
            stroke={node.color}
            strokeWidth="1.5"
            opacity={node.active ? 1 : 0.6}
          />
          {node.key === 'battery' && (
            <clipPath id="battery-clip">
              <rect x="-5" y="-7" width="10" height="16" rx="1" />
            </clipPath>
          )}
          {node.key === 'battery' && soc !== null && (
            <rect
              x="-5"
              y={-7 + 16 * (1 - soc / 100)}
              width="10"
              height={16 * (soc / 100)}
              fill="#FF6A13"
              opacity="0.55"
              clipPath="url(#battery-clip)"
            />
          )}
          <path
            d={ICONS[node.key]}
            transform="translate(-12 -12)"
            fill="none"
            stroke={node.color}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <text
            y={r + 22}
            textAnchor="middle"
            className="fill-mute text-[10px] uppercase"
            letterSpacing="0.08em"
          >
            {node.label}
          </text>
          <text y={r + 38} textAnchor="middle" className="fill-ink font-mono text-[12px]">
            {node.value}
          </text>
          {node.caption && (
            <text y={-r - 10} textAnchor="middle" className="fill-mute font-mono text-[10px]">
              {node.caption}
            </text>
          )}
        </g>
      ))}
    </svg>
  )
}
