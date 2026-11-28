import type { ComponentType } from 'react'
import { GlassCard } from '@/components/ui/GlassCard'
import { BellIcon, BoltIcon, ChartIcon, ChatIcon, FileIcon, ShieldIcon } from '@/components/ui/icons'
import { FEATURES } from '@/content/landing'
import { cn } from '@/lib/cn'
import { Reveal } from './Reveal'
import { Section, SectionHeading } from './SectionHeading'

const ICONS: Record<string, ComponentType<{ size?: number }>> = {
  flow: BoltIcon,
  suryaa: ChatIcon,
  forecast: ChartIcon,
  bills: FileIcon,
  automation: ShieldIcon,
  alerts: BellIcon,
}

const SPANS = { wide: 'lg:col-span-2', tall: 'lg:row-span-2', base: '' } as const

function FlowVisual() {
  return (
    <svg viewBox="0 0 320 90" className="mt-6 h-24 w-full" aria-hidden>
      {[
        { x: 30, color: '#FFC72C', label: 'Solar' },
        { x: 120, color: '#FF6A13', label: 'Battery' },
        { x: 210, color: 'var(--color-ink)', label: 'Home' },
        { x: 290, color: '#C7CBD1', label: 'Grid' },
      ].map((node, i, all) => (
        <g key={node.label}>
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
  return (
    <Section id="features">
      <SectionHeading eyebrow="Features" title="Everything your solar never told you." />
      <div className="mt-12 grid auto-rows-[minmax(220px,auto)] gap-4 md:grid-cols-2 lg:mt-16 lg:grid-cols-3">
        {FEATURES.map((feature, i) => {
          const Icon = ICONS[feature.key] ?? BoltIcon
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
                {feature.key === 'flow' && <FlowVisual />}
                {feature.key === 'suryaa' && (
                  <div className="mt-auto space-y-2 pt-8">
                    {[
                      'How much did I save this week?',
                      'Will my battery last tonight?',
                      'What does error E04 mean?',
                    ].map((q) => (
                      <p
                        key={q}
                        className="w-fit rounded-full border border-line px-3 py-1.5 text-[12px] text-ink-2"
                      >
                        {q}
                      </p>
                    ))}
                  </div>
                )}
              </GlassCard>
            </Reveal>
          )
        })}
      </div>
    </Section>
  )
}
