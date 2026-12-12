import { memo, useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import {
  curveSegments,
  latestMeasuredIndex,
  niceAxis,
  type CurveKey,
  type CurvePoint,
} from '@/features/energy/flowView'
import { formatKw, formatKwh } from '@/features/energy/systemView'
import { cn } from '@/lib/cn'

type Series = {
  key: CurveKey
  label: string
  /** Text colour class; strokes use currentColor. */
  tone: string
  dashed?: boolean
  area?: boolean
}

const ALL_SERIES: Series[] = [
  { key: 'solar', label: 'Solar', tone: 'text-[#d39b00] dark:text-solar-ink', area: true },
  { key: 'home', label: 'Home use', tone: 'text-ink' },
  { key: 'battery', label: 'Battery (net)', tone: 'text-volta-ink' },
  { key: 'grid', label: 'Grid (net)', tone: 'text-steel dark:text-silver', dashed: true },
]

/** Signed net flows in words: never a bare minus sign in the readout. */
function readout(key: CurveKey, kw: number): string {
  if (key === 'solar' || key === 'home' || Math.abs(kw) < 0.005) return formatKw(Math.abs(kw))
  if (key === 'battery') return `${kw > 0 ? 'Discharging' : 'Charging'} ${formatKw(Math.abs(kw))}`
  return `${kw > 0 ? 'Importing' : 'Exporting'} ${formatKw(Math.abs(kw))}`
}

const signedKwh = (kwh: number) => {
  const text = formatKwh(Math.abs(kwh)).replace(' kWh', '')
  return kwh <= -0.005 ? `−${text}` : text
}

const HEIGHT = 220
const PAD = { left: 36, right: 10, top: 12, bottom: 26 }

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    setWidth(el.clientWidth)
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry!.contentRect.width)))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

function statusText(point: CurvePoint): string {
  if (point.status === 'gap') return 'No readings in this hour'
  if (point.status === 'future') return 'Not yet'
  if (point.inProgress) return 'In progress — average so far'
  if (point.status === 'partial' && point.coverage !== null)
    return `Partial — readings for ${Math.round(point.coverage * 100)}% of the hour`
  return 'Full hour'
}

export const PowerCurve = memo(function PowerCurve({
  points,
  showBattery,
  showGrid,
}: {
  points: readonly CurvePoint[]
  showBattery: boolean
  showGrid: boolean
}) {
  const available = useMemo(
    () =>
      ALL_SERIES.filter(
        (s) => (showBattery || !s.key.startsWith('battery')) && (showGrid || !s.key.startsWith('grid')),
      ),
    [showBattery, showGrid],
  )
  const [hidden, setHidden] = useState<ReadonlySet<CurveKey>>(new Set())
  const visible = available.filter((s) => !hidden.has(s.key))
  const [ref, width] = useWidth<HTMLDivElement>()
  const [selected, setSelected] = useState<number | null>(null)
  const latest = latestMeasuredIndex(points)
  const index = selected ?? latest ?? 0
  const point = points[index]

  const values = points.flatMap((p) => (p.kw ? visible.map((s) => p.kw![s.key]) : [0]))
  const axis = niceAxis(Math.max(0.1, ...values), 4, Math.min(0, ...values))
  const n = Math.max(1, points.length)
  const plotW = Math.max(0, width - PAD.left - PAD.right)
  const plotH = HEIGHT - PAD.top - PAD.bottom
  const bw = plotW / n
  const x = (i: number) => PAD.left + (i + 0.5) * bw
  const y = (kw: number) => PAD.top + plotH - ((kw - axis.min) / (axis.max - axis.min)) * plotH
  const labelEvery = width < 480 ? 6 : 3

  const pickFromPointer = (event: PointerEvent<SVGSVGElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    const i = Math.floor((event.clientX - rect.left - PAD.left) / bw)
    if (i >= 0 && i < n) setSelected(i)
  }

  const toggle = (key: CurveKey) =>
    setHidden((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Series shown on the chart">
        {available.map((s) => {
          const on = !hidden.has(s.key)
          return (
            <button
              key={s.key}
              type="button"
              aria-pressed={on}
              onClick={() => toggle(s.key)}
              className={cn(
                'inline-flex min-h-8 items-center gap-1.5 rounded-full border px-2.5 text-[11px] transition-colors',
                on ? 'border-line-strong bg-surface-2/70 text-ink' : 'border-line text-mute line-through',
              )}
            >
              <svg width="16" height="8" aria-hidden className={s.tone}>
                <line
                  x1="1"
                  x2="15"
                  y1="4"
                  y2="4"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeDasharray={s.dashed ? '3 2' : undefined}
                />
              </svg>
              {s.label}
            </button>
          )
        })}
      </div>

      <div ref={ref} className="relative w-full">
        {width > 0 && (
          <svg
            width={width}
            height={HEIGHT}
            className="block touch-pan-y select-none"
            aria-hidden
            onPointerDown={pickFromPointer}
            onPointerMove={(event) => {
              if (event.pointerType === 'mouse' || event.buttons) pickFromPointer(event)
            }}
          >
            <defs>
              <pattern
                id="lf-gap"
                width="6"
                height="6"
                patternUnits="userSpaceOnUse"
                patternTransform="rotate(45)"
              >
                <line
                  x1="0"
                  y1="0"
                  x2="0"
                  y2="6"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  className="text-ink"
                  strokeOpacity="0.12"
                />
              </pattern>
            </defs>
            {/* Axis grid */}
            {axis.ticks.map((t) => (
              <g key={t}>
                <line
                  x1={PAD.left}
                  x2={width - PAD.right}
                  y1={y(t)}
                  y2={y(t)}
                  stroke="currentColor"
                  className="text-ink"
                  strokeOpacity={t === 0 ? 0.25 : 0.07}
                />
                <text
                  x={PAD.left - 6}
                  y={y(t) + 3.5}
                  textAnchor="end"
                  className="fill-mute font-mono text-[10px]"
                >
                  {t % 1 === 0 ? t : t.toFixed(1)}
                </text>
              </g>
            ))}
            {/* Gap and partial hour bands */}
            {points.map((p) =>
              p.status === 'gap' ? (
                <rect
                  key={p.index}
                  x={PAD.left + p.index * bw}
                  y={PAD.top}
                  width={bw}
                  height={plotH}
                  fill="url(#lf-gap)"
                />
              ) : p.status === 'partial' ? (
                <rect
                  key={p.index}
                  x={PAD.left + p.index * bw}
                  y={PAD.top}
                  width={bw}
                  height={plotH}
                  fill="currentColor"
                  className="text-ink"
                  opacity="0.035"
                />
              ) : null,
            )}
            {/* Selected hour */}
            {point && (
              <rect
                x={PAD.left + index * bw}
                y={PAD.top}
                width={bw}
                height={plotH}
                fill="currentColor"
                className="text-volta-ink"
                opacity="0.1"
              />
            )}
            {/* Series */}
            {visible.map((s) =>
              curveSegments(points, s.key).map((segment) => {
                const line = segment
                  .map((p, i) => `${i ? 'L' : 'M'}${x(p.index).toFixed(1)} ${y(p.kw).toFixed(1)}`)
                  .join(' ')
                const first = segment[0]!
                const last = segment.at(-1)!
                return (
                  <g key={`${s.key}-${first.index}`} className={s.tone}>
                    {s.area && segment.length > 1 && (
                      <path
                        d={`${line} L${x(last.index).toFixed(1)} ${y(0)} L${x(first.index).toFixed(1)} ${y(0)} Z`}
                        fill="currentColor"
                        opacity="0.16"
                      />
                    )}
                    <path
                      d={line}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={s.key === 'home' ? 1.75 : 1.5}
                      strokeDasharray={s.dashed ? '4 3' : undefined}
                      strokeLinejoin="round"
                    />
                    {segment.map((p) => {
                      const partial = points[p.index]?.status === 'partial'
                      if (!partial && segment.length > 1) return null
                      return (
                        <circle
                          key={p.index}
                          cx={x(p.index)}
                          cy={y(p.kw)}
                          r="2.5"
                          fill={partial ? 'var(--color-surface)' : 'currentColor'}
                          stroke="currentColor"
                          strokeWidth="1.25"
                        />
                      )
                    })}
                  </g>
                )
              }),
            )}
            {/* Hour labels */}
            {points.map((p) =>
              p.index % labelEvery === 0 ? (
                <text
                  key={p.index}
                  x={PAD.left + p.index * bw}
                  y={HEIGHT - 8}
                  textAnchor="middle"
                  className="fill-mute font-mono text-[10px]"
                >
                  {p.label}
                </text>
              ) : null,
            )}
          </svg>
        )}
        {!width && <div style={{ height: HEIGHT }} />}
      </div>
      <p className="-mt-1 text-[11px] text-mute">
        Average power in each hour, in kW (the same number as the kWh used or made that hour). Battery and grid
        are net: above zero the battery is discharging or the home is importing, below zero it is charging or
        exporting. Hatched hours have no readings; hollow dots mark partial hours.
      </p>

      {point && (
        <div className="rounded-xl border border-line bg-surface-2/40 p-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <label htmlFor="lf-hour" className="text-[12px] font-medium text-ink">
              {point.label}
              {points[index + 1] ? `–${points[index + 1]!.label}` : ''}
            </label>
            <span className="text-[11px] text-mute" aria-live="polite">
              {statusText(point)}
            </span>
          </div>
          <input
            id="lf-hour"
            type="range"
            min={0}
            max={n - 1}
            value={index}
            onChange={(event) => setSelected(Number(event.target.value))}
            aria-valuetext={`${point.label}, ${statusText(point)}`}
            className="mt-2 h-8 w-full accent-volta"
          />
          {point.kw ? (
            <dl className="mt-1 grid grid-cols-1 gap-x-4 gap-y-1.5 text-[12px] min-[480px]:grid-cols-2 lg:grid-cols-3">
              {available.map((s) => (
                <div key={s.key} className="flex min-w-0 items-baseline justify-between gap-2">
                  <dt className="truncate text-mute">{s.label}</dt>
                  <dd className="font-mono whitespace-nowrap text-ink">{readout(s.key, point.kw![s.key])}</dd>
                </div>
              ))}
            </dl>
          ) : null}
        </div>
      )}

      <details className="text-[12px]">
        <summary className="cursor-pointer text-mute hover:text-ink">
          Show the hourly numbers as a table
        </summary>
        <div className="mt-2 max-h-72 overflow-auto">
          <table className="w-full min-w-[480px] border-collapse text-left">
            <caption className="sr-only">
              Energy per hour today, in kWh. Battery and grid are net: negative means charging or exporting.
            </caption>
            <thead>
              <tr className="text-mute">
                <th scope="col" className="py-1 pr-2 font-medium">
                  Hour
                </th>
                {available.map((s) => (
                  <th key={s.key} scope="col" className="py-1 pr-2 text-right font-medium">
                    {s.label} (kWh)
                  </th>
                ))}
                <th scope="col" className="py-1 text-right font-medium">
                  Readings
                </th>
              </tr>
            </thead>
            <tbody className="font-mono">
              {points
                .filter((p) => p.status !== 'future')
                .map((p) => (
                  <tr key={p.index} className="border-t border-line">
                    <th scope="row" className="py-1 pr-2 font-normal text-ink">
                      {p.label}
                    </th>
                    {available.map((s) => (
                      <td key={s.key} className="py-1 pr-2 text-right text-ink-2">
                        {p.kw ? signedKwh(p.kwh[s.key]) : '—'}
                      </td>
                    ))}
                    <td className="py-1 text-right text-mute">
                      {p.status === 'gap'
                        ? 'none'
                        : p.status === 'partial'
                          ? p.inProgress
                            ? 'so far'
                            : 'partial'
                          : 'full'}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  )
})
