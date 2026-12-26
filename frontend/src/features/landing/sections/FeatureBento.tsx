import type { ComponentType } from 'react'
import { Link } from 'react-router'
import { GlassCard } from '@/components/ui/GlassCard'
import {
  ArrowRightIcon,
  BellIcon,
  BoltIcon,
  ChartIcon,
  ChatIcon,
  FileIcon,
  GridIcon,
  ShieldIcon,
  SparkleIcon,
} from '@/components/ui/icons'
import { featuresContent, type FeatureKey } from '@/content/landing'
import { cn } from '@/lib/cn'
import { Reveal } from './Reveal'
import { Section, SectionHeading } from './SectionHeading'

const ICONS: Record<FeatureKey, ComponentType<{ size?: number }>> = {
  flow: BoltIcon,
  suryaa: ChatIcon,
  forecast: ChartIcon,
  bills: FileIcon,
  automation: ShieldIcon,
  alerts: BellIcon,
  inverters: GridIcon,
  aiApps: SparkleIcon,
}

const SPANS = { wide: 'lg:col-span-2', tall: 'lg:row-span-2', base: '' } as const

function FlowVisual({ labels }: { labels: { solar: string; battery: string; home: string; grid: string } }) {
  return (
    <svg viewBox="0 0 320 90" className="mt-6 h-24 w-full" aria-hidden>
      {[
        { x: 30, color: '#FFC72C', label: labels.solar },
        { x: 120, color: '#FF6A13', label: labels.battery },
        { x: 210, color: 'var(--color-ink)', label: labels.home },
        { x: 290, color: '#C7CBD1', label: labels.grid },
      ].map((node, i, all) => (
        <g key={node.x}>
          {i < all.length - 1 && (
            <line
              x1={node.x + 14}
              y1="36"
              x2={all[i + 1]!.x - 14}
              y2="36"
              stroke={node.color}
              strokeWidth="2"
              strokeDasharray="4 6"
            >
              <animate attributeName="stroke-dashoffset" from="20" to="0" dur="1s" repeatCount="indefinite" />
            </line>
          )}
          <circle cx={node.x} cy="36" r="12" fill="none" stroke={node.color} strokeWidth="1.5" />
          <circle cx={node.x} cy="36" r="4" fill={node.color} />
          <text x={node.x} y="72" textAnchor="middle" className="fill-mute font-mono text-[10px]">
            {node.label}
          </text>
        </g>
      ))}
    </svg>
  )
}

export function FeatureBento() {
  const t = featuresContent
  return (
    <Section id="features">
      <SectionHeading eyebrow={t.eyebrow} title={t.title} />
      <div className="mt-12 grid auto-rows-[minmax(220px,auto)] gap-4 md:grid-cols-2 lg:mt-16 lg:grid-cols-3">
        {t.items.map((feature, i) => {
          const Icon = ICONS[feature.key]
          return (
            <Reveal key={feature.key} delay={i * 0.05} className={cn(SPANS[feature.span])}>
              <GlassCard className="group flex h-full flex-col p-6 transition-colors duration-300 hover:border-volta/40 lg:p-8">
                <span className="grid size-10 place-items-center rounded-[12px] bg-surface-2 text-accent-ink">
                  <Icon size={20} />
                </span>
                <h3 className="mt-6 font-display text-[22px] leading-tight font-medium tracking-[-0.02em] text-ink">
                  {feature.title}
                </h3>
                <p className="mt-2 max-w-[420px] text-[14px] leading-relaxed text-ink-2">{feature.body}</p>
                {feature.key === 'flow' && <FlowVisual labels={t.flowLabels} />}
                {feature.key === 'suryaa' && (
                  <div className="mt-auto space-y-2 pt-8">
                    {t.suryaaQuestions.map((q) => (
                      <p
                        key={q}
                        className="w-fit max-w-full rounded-full border border-line px-3 py-1.5 text-[12px] text-ink-2"
                      >
                        {q}
                      </p>
                    ))}
                  </div>
                )}
                {feature.link && (
                  <Link
                    to={feature.link.href}
                    className={cn(
                      'inline-flex w-fit items-center gap-1.5 text-[13px] font-medium text-accent-ink hover:underline',
                      feature.key === 'suryaa' ? 'mt-6' : 'mt-auto pt-6',
                    )}
                  >
                    {feature.link.label} <ArrowRightIcon size={14} />
                  </Link>
                )}
              </GlassCard>
            </Reveal>
          )
        })}
      </div>
    </Section>
  )
}
