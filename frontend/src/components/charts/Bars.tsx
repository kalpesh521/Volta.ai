import { useId } from 'react'

type Bar = { label: string; value: number; highlight?: boolean }

export function Bars({
  data,
  height = 140,
  unit = 'kWh',
  ariaLabel,
}: {
  data: readonly Bar[]
  height?: number
  unit?: string
  ariaLabel: string
}) {
  const gradient = useId()
  const max = Math.max(1, ...data.map((bar) => bar.value))
  return (
    <figure aria-label={ariaLabel} className="w-full">
      <svg
        viewBox={`0 0 ${data.length * 40} ${height}`}
        className="w-full"
        style={{ height }}
        role="img"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#FFC72C" />
            <stop offset="1" stopColor="#FF6A13" />
          </linearGradient>
        </defs>
        {data.map((bar, i) => {
          const h = Math.max(2, (bar.value / max) * (height - 4))
          return (
            <rect
              key={`${bar.label}-${i}`}
              className="grow-bar"
              style={{ animationDelay: `${i * 60}ms` }}
              x={i * 40 + 9}
              y={height - h}
              width={22}
              height={h}
              rx={4}
              fill={`url(#${gradient})`}
              opacity={bar.highlight === false ? 0.55 : 1}
            >
              <title>{`${bar.label}: ${bar.value.toFixed(1)} ${unit}`}</title>
            </rect>
          )
        })}
      </svg>
      <figcaption className="mt-2 flex">
        {data.map((bar, i) => (
          <span key={`${bar.label}-${i}`} className="flex-1 text-center font-mono text-[10px] text-mute">
            {bar.label}
          </span>
        ))}
      </figcaption>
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
