import { useId } from 'react'

type Point = { x: number; y: number; low?: number; high?: number }

type AreaChartProps = {
  points: readonly Point[]
  height?: number
  color?: string
  dashed?: boolean
  band?: boolean
  yMax?: number
  threshold?: { value: number; label: string }
  xLabels?: readonly string[]
  ariaLabel: string
}

const WIDTH = 400

export function AreaChart({
  points,
  height = 150,
  color = '#FFC72C',
  dashed,
  band,
  yMax,
  threshold,
  xLabels,
  ariaLabel,
}: AreaChartProps) {
  const gradient = useId()
  if (!points.length) return null
  const max = yMax ?? Math.max(0.1, ...points.map((p) => p.high ?? p.y)) * 1.1
  const minX = points[0]!.x
  const spanX = Math.max(1, points.at(-1)!.x - minX)
  const sx = (x: number) => ((x - minX) / spanX) * WIDTH
  const sy = (y: number) => height - (y / max) * height
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)} ${sy(p.y).toFixed(1)}`).join(' ')
  const area = `${line} L${WIDTH} ${height} L0 ${height} Z`
  const bandPath = band
    ? `${points.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)} ${sy(p.high ?? p.y).toFixed(1)}`).join(' ')} ${[
        ...points,
      ]
        .reverse()
        .map((p) => `L${sx(p.x).toFixed(1)} ${sy(p.low ?? p.y).toFixed(1)}`)
        .join(' ')} Z`
    : null

  return (
    <figure className="w-full" aria-label={ariaLabel}>
      <svg
        viewBox={`0 0 ${WIDTH} ${height}`}
        className="w-full overflow-visible"
        role="img"
        preserveAspectRatio="none"
        style={{ height }}
      >
        <defs>
          <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor={color} stopOpacity="0.35" />
            <stop offset="1" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75].map((f) => (
          <line
            key={f}
            x1="0"
            x2={WIDTH}
            y1={height * f}
            y2={height * f}
            stroke="currentColor"
            className="text-ink"
            strokeOpacity="0.06"
          />
        ))}
        {bandPath && <path d={bandPath} fill={color} opacity={0.12} />}
        <path d={area} fill={`url(#${gradient})`} />
        <path
          d={line}
          fill="none"
          stroke={color}
          strokeWidth="1.5"
          strokeDasharray={dashed ? '5 4' : undefined}
          vectorEffect="non-scaling-stroke"
        />
        {threshold && (
          <g>
            <line
              x1="0"
              x2={WIDTH}
              y1={sy(threshold.value)}
              y2={sy(threshold.value)}
              stroke="#C7CBD1"
              strokeDasharray="4 4"
              vectorEffect="non-scaling-stroke"
            />
          </g>
        )}
      </svg>
      {(xLabels || threshold) && (
        <figcaption className="mt-2 flex justify-between font-mono text-[10px] text-mute">
          {xLabels?.map((label, i) => (
            <span key={`${i}-${label}`}>{label}</span>
          ))}
          {!xLabels && threshold && <span>{threshold.label}</span>}
        </figcaption>
      )}
    </figure>
  )
}
