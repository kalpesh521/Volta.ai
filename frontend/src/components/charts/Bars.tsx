import { useId } from 'react'
import { cn } from '@/lib/cn'

/**
 * `value: null` (or `state: 'empty'`) draws a hollow stub — "no data" is never a 0 bar.
 * `state: 'partial'` draws a lighter bar with a dashed outline (data for part of the period).
 * `state: 'pending'` draws a muted placeholder while the value loads.
 */
export type Bar = {
  label: string
  value: number | null
  highlight?: boolean
  state?: 'partial' | 'empty' | 'pending'
  /** Tooltip / screen-reader text; defaults to "label: value unit". */
  title?: string
  /** Second caption line under the label (e.g. the kWh value). */
  sublabel?: string
  /** Marks the current period (bold caption). */
  emphasize?: boolean
}

const STUB = 8

export function Bars({
  data,
  height = 140,
  unit = 'kWh',
  ariaLabel,
  maxValue,
}: {
  data: readonly Bar[]
  height?: number
  unit?: string
  ariaLabel: string
  /** Scale ceiling; defaults to the largest visible value. */
  maxValue?: number
}) {
  const gradient = useId()
  const values = data.map((bar) => (bar.state === 'empty' ? null : bar.value)).filter((v) => v !== null)
  const ceiling = maxValue ?? Math.max(0, ...values)
  const max = ceiling > 0 ? ceiling : 1
  const titleOf = (bar: Bar) =>
    bar.title ??
    (bar.value === null ? `${bar.label}: no data` : `${bar.label}: ${bar.value.toFixed(1)} ${unit}`)
  return (
    <figure role="group" aria-label={ariaLabel} className="w-full">
      <svg
        viewBox={`0 0 ${data.length * 40} ${height}`}
        className="w-full"
        style={{ height }}
        aria-hidden
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#FFC72C" />
            <stop offset="1" stopColor="#FF6A13" />
          </linearGradient>
        </defs>
        {data.map((bar, i) => {
          const key = `${bar.label}-${i}`
          const x = i * 40 + 9
          if (bar.state === 'pending') {
            const h = height * 0.25
            return (
              <rect
                key={key}
                x={x}
                y={height - h}
                width={22}
                height={h}
                rx={4}
                className="fill-line"
                opacity={0.5}
              >
                <title>{titleOf(bar)}</title>
              </rect>
            )
          }
          if (bar.value === null || bar.state === 'empty') {
            return (
              <rect
                key={key}
                x={x + 0.5}
                y={height - STUB - 0.5}
                width={21}
                height={STUB}
                rx={3}
                fill="none"
                className="stroke-mute"
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke"
                opacity={0.7}
              >
                <title>{titleOf(bar)}</title>
              </rect>
            )
          }
          const h = Math.max(2, (Math.max(0, bar.value) / max) * (height - 4))
          const partial = bar.state === 'partial'
          return (
            <rect
              key={key}
              className="grow-bar"
              style={{ animationDelay: `${i * 60}ms` }}
              x={x}
              y={height - h}
              width={22}
              height={h}
              rx={4}
              fill={`url(#${gradient})`}
              fillOpacity={partial ? 0.45 : 1}
              stroke={partial ? '#FF6A13' : undefined}
              strokeDasharray={partial ? '3 2' : undefined}
              vectorEffect={partial ? 'non-scaling-stroke' : undefined}
              opacity={bar.highlight === false ? 0.55 : 1}
            >
              <title>{titleOf(bar)}</title>
            </rect>
          )
        })}
      </svg>
      <figcaption className="mt-2 flex" aria-hidden>
        {data.map((bar, i) => (
          <span
            key={`${bar.label}-${i}`}
            className={cn(
              'flex flex-1 flex-col items-center text-center font-mono text-[10px] text-mute',
              bar.emphasize && 'font-semibold text-ink',
            )}
          >
            {bar.label}
            {bar.sublabel !== undefined && (
              <span className={cn('text-[9px] font-normal', bar.emphasize ? 'text-ink-2' : 'text-mute')}>
                {bar.sublabel}
              </span>
            )}
          </span>
        ))}
      </figcaption>
      <ul className="sr-only">
        {data.map((bar, i) => (
          <li key={`${bar.label}-${i}`}>{titleOf(bar)}</li>
        ))}
      </ul>
    </figure>
  )
}

export function PairedBars({
  data,
  height = 110,
  ariaLabel,
}: {
  data: readonly { label: string; a: number; b: number }[]
  height?: number
  ariaLabel: string
}) {
  const max = Math.max(1, ...data.flatMap((d) => [d.a, d.b]))
  return (
    <svg
      viewBox={`0 0 ${data.length * 24} ${height}`}
      className="w-full"
      role="img"
      aria-label={ariaLabel}
      preserveAspectRatio="none"
    >
      {data.map((d, i) => (
        <g key={i}>
          <title>{`${d.label}: import ${d.a} kWh, export ${d.b} kWh`}</title>
          <rect
            x={i * 24 + 4}
            y={height - (d.a / max) * height}
            width={7}
            height={(d.a / max) * height}
            rx={2}
            fill="#C7CBD1"
            opacity={0.7}
          />
          <rect
            x={i * 24 + 13}
            y={height - (d.b / max) * height}
            width={7}
            height={(d.b / max) * height}
            rx={2}
            fill="#FFC72C"
          />
        </g>
      ))}
    </svg>
  )
}

export type BarSeries = {
  key: string
  label: string
  /** Tailwind fill class (theme-aware), e.g. "fill-ink". Ignored when `gradient` is set. */
  fillClass?: string
  /** Draw this series with the solar gradient. */
  gradient?: boolean
}

/** One group per period with one bar per series; same empty / partial / pending rules as `Bars`. */
export type BarGroup = {
  label: string
  /** One value per series, in series order; null = no data. */
  values: readonly (number | null)[]
  state?: 'partial' | 'empty' | 'pending'
  title: string
  sublabel?: string
  emphasize?: boolean
}

export function GroupedBars({
  series,
  data,
  height = 140,
  ariaLabel,
  maxValue,
}: {
  series: readonly BarSeries[]
  data: readonly BarGroup[]
  height?: number
  ariaLabel: string
  maxValue?: number
}) {
  const gradient = useId()
  const values = data.flatMap((g) => (g.state === 'empty' ? [] : g.values)).filter((v) => v !== null)
  const ceiling = maxValue ?? Math.max(0, ...values)
  const max = ceiling > 0 ? ceiling : 1
  const slot = 40
  const inner = 28
  const gap = 2
  const width = (inner - gap * (series.length - 1)) / series.length
  return (
    <figure role="group" aria-label={ariaLabel} className="w-full">
      <svg
        viewBox={`0 0 ${data.length * slot} ${height}`}
        className="w-full"
        style={{ height }}
        aria-hidden
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#FFC72C" />
            <stop offset="1" stopColor="#FF6A13" />
          </linearGradient>
        </defs>
        {data.map((group, i) => {
          const x0 = i * slot + (slot - inner) / 2
          const partial = group.state === 'partial'
          return (
            <g key={`${group.label}-${i}`}>
              <title>{group.title}</title>
              {series.map((s, j) => {
                const x = x0 + j * (width + gap)
                const value = group.values[j] ?? null
                if (group.state === 'pending') {
                  const h = height * 0.25
                  return (
                    <rect
                      key={s.key}
                      x={x}
                      y={height - h}
                      width={width}
                      height={h}
                      rx={3}
                      className="fill-line"
                      opacity={0.5}
                    />
                  )
                }
                if (value === null || group.state === 'empty') {
                  return (
                    <rect
                      key={s.key}
                      x={x + 0.5}
                      y={height - STUB - 0.5}
                      width={width - 1}
                      height={STUB}
                      rx={2}
                      fill="none"
                      className="stroke-mute"
                      strokeDasharray="3 3"
                      vectorEffect="non-scaling-stroke"
                      opacity={0.7}
                    />
                  )
                }
                const h = Math.max(2, (Math.max(0, value) / max) * (height - 4))
                return (
                  <rect
                    key={s.key}
                    className={cn('grow-bar', !s.gradient && s.fillClass)}
                    style={{ animationDelay: `${i * 60}ms` }}
                    x={x}
                    y={height - h}
                    width={width}
                    height={h}
                    rx={3}
                    fill={s.gradient ? `url(#${gradient})` : undefined}
                    fillOpacity={partial ? 0.45 : 1}
                    stroke={partial ? '#FF6A13' : undefined}
                    strokeDasharray={partial ? '3 2' : undefined}
                    vectorEffect={partial ? 'non-scaling-stroke' : undefined}
                  />
                )
              })}
            </g>
          )
        })}
      </svg>
      <figcaption className="mt-2 flex" aria-hidden>
        {data.map((group, i) => (
          <span
            key={`${group.label}-${i}`}
            className={cn(
              'flex min-w-0 flex-1 flex-col items-center text-center font-mono text-[10px] text-mute',
              group.emphasize && 'font-semibold text-ink',
            )}
          >
            {group.label}
            {group.sublabel !== undefined && (
              <span className={cn('text-[9px] font-normal', group.emphasize ? 'text-ink-2' : 'text-mute')}>
                {group.sublabel}
              </span>
            )}
          </span>
        ))}
      </figcaption>
      <ul className="sr-only">
        {data.map((group, i) => (
          <li key={`${group.label}-${i}`}>{group.title}</li>
        ))}
      </ul>
    </figure>
  )
}
