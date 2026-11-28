import { motion, useScroll, useSpring, useTransform, type MotionValue } from 'motion/react'
import { useRef, type ReactNode } from 'react'
import { HOW_IT_WORKS } from '@/content/landing'
import { Section, SectionHeading } from './SectionHeading'

function ConnectVisual() {
  return (
    <svg viewBox="0 0 220 96" className="h-24 w-full" aria-hidden>
      {[
        { x: 28, label: 'Panels' },
        { x: 110, label: 'Inverter' },
        { x: 192, label: 'Volta' },
      ].map((node, i) => (
        <g key={node.label}>
          <circle
            cx={node.x}
            cy="40"
            r="17"
            fill="var(--color-surface-2)"
            stroke="var(--color-line-strong)"
          />
          <circle cx={node.x} cy="40" r="5" fill={i === 2 ? '#FF6A13' : '#FFC72C'}>
            <animate
              attributeName="r"
              values="4;6;4"
              dur="2s"
              begin={`${i * 0.4}s`}
              repeatCount="indefinite"
            />
          </circle>
          <text x={node.x} y="80" textAnchor="middle" className="fill-mute font-mono text-[9px]">
            {node.label}
          </text>
        </g>
      ))}
      {[45, 127].map((x) => (
        <line
          key={x}
          x1={x}
          y1="40"
          x2={x + 48}
          y2="40"
          stroke="#FF8A1F"
          strokeWidth="2"
          strokeDasharray="4 5"
        >
          <animate attributeName="stroke-dashoffset" from="18" to="0" dur="0.9s" repeatCount="indefinite" />
        </line>
      ))}
    </svg>
  )
}

function SetupVisual() {
  const circumference = 2 * Math.PI * 30
  return (
    <div className="flex h-24 items-center gap-5">
      <svg viewBox="0 0 80 80" className="size-20 shrink-0" aria-hidden>
        <circle cx="40" cy="40" r="30" fill="none" stroke="var(--color-surface-2)" strokeWidth="6" />
        <circle
          cx="40"
          cy="40"
          r="30"
          fill="none"
          stroke="#FF8A1F"
          strokeWidth="6"
          strokeLinecap="round"
          strokeDasharray={`${circumference * 0.82} ${circumference}`}
          transform="rotate(-90 40 40)"
        />
        <text x="40" y="45" textAnchor="middle" className="fill-ink font-mono text-[14px]">
          3:00
        </text>
      </svg>
      <ul className="flex flex-wrap gap-1.5">
        {['Panels', 'Battery', 'Tariff', 'Appliances'].map((chip, i) => (
          <li
            key={chip}
            className={`rounded-full px-2.5 py-1 text-[11px] ${i < 3 ? 'bg-volta/15 text-accent-ink' : 'border border-line text-mute'}`}
          >
            {i < 3 ? '✓ ' : ''}
            {chip}
          </li>
        ))}
      </ul>
    </div>
  )
}

function AnswerVisual() {
  return (
    <div className="flex h-24 flex-col justify-center gap-2">
      <p className="w-fit rounded-[12px] rounded-bl-[4px] border border-line bg-surface-2 px-3 py-1.5 text-[12px] text-ink">
        Run the geyser at 12:30 instead.
      </p>
      <p className="flex items-baseline gap-2">
        <span className="font-mono text-[26px] leading-none text-sunrise tabular">₹2,340</span>
        <span className="text-[11px] text-mute">saved this month</span>
      </p>
    </div>
  )
}

const VISUALS = [ConnectVisual, SetupVisual, AnswerVisual]

function StepNode({ progress, index }: { progress: MotionValue<number>; index: number }) {
  const at = index / (HOW_IT_WORKS.length - 1)
  const lit = useTransform(progress, [Math.max(0, at - 0.08), at], [0, 1])
  const scale = useTransform(lit, [0, 1], [0.8, 1])
  return (
    <div className="relative grid size-12 place-items-center">
      <span className="absolute inset-0 rounded-full border border-line-strong bg-bg" />
      <motion.span
        style={{ opacity: lit, scale }}
        className="absolute inset-0 rounded-full bg-sunrise shadow-[0_0_28px_rgba(255,140,30,0.55)]"
      />
      <span className="relative font-mono text-[13px] font-medium text-ink mix-blend-normal">
        {HOW_IT_WORKS[index]!.step}
      </span>
    </div>
  )
}

function StepCard({ index, children }: { index: number; children: ReactNode }) {
  const item = HOW_IT_WORKS[index]!
  return (
    <motion.article
      initial={{ opacity: 0, y: 32 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-80px' }}
      transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1], delay: index * 0.12 }}
      className="group glass relative h-full overflow-hidden rounded-[20px] p-6 transition-transform duration-500 ease-out-expo hover:-translate-y-1 lg:p-7"
    >
      <div className="pointer-events-none absolute -top-24 -right-24 size-56 rounded-full bg-volta/10 opacity-0 blur-3xl transition-opacity duration-500 group-hover:opacity-100" />
      {children}
      <h3 className="mt-6 font-display text-[22px] leading-tight font-medium tracking-[-0.02em] text-ink">
        {item.title}
      </h3>
      <p className="mt-2 text-[14px] leading-relaxed text-ink-2">{item.body}</p>
    </motion.article>
  )
}

export function ThreeSteps() {
  const ref = useRef<HTMLDivElement>(null)
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start 85%', 'end 55%'] })
  const progress = useSpring(scrollYProgress, { stiffness: 120, damping: 30, mass: 0.4 })

  return (
    <Section>
      <SectionHeading
        eyebrow="How it works"
        title={
          <>
            Up and running in <span className="text-sunrise">three steps.</span>
          </>
        }
        body="From rooftop to real answers in an afternoon. No new hardware, no rewiring."
        align="center"
      />

      <div ref={ref} className="relative mt-14 lg:mt-20">
        <div className="absolute top-6 right-[16.66%] left-[16.66%] hidden h-px bg-line-strong lg:block">
          <motion.div
            style={{ scaleX: progress }}
            className="h-full origin-left bg-sunrise shadow-[0_0_12px_rgba(255,140,30,0.7)]"
          />
        </div>
        <div className="absolute top-6 bottom-6 left-6 w-px bg-line-strong lg:hidden">
          <motion.div style={{ scaleY: progress }} className="h-full w-full origin-top bg-sunrise" />
        </div>

        <ol className="grid gap-6 lg:grid-cols-3 lg:gap-6">
          {HOW_IT_WORKS.map((item, i) => {
            const Visual = VISUALS[i]!
            return (
              <li
                key={item.step}
                className="grid grid-cols-[48px_1fr] gap-4 lg:grid-cols-1 lg:justify-items-center lg:gap-8"
              >
                <StepNode progress={progress} index={i} />
                <div className="h-full w-full">
                  <StepCard index={i}>
                    <Visual />
                  </StepCard>
                </div>
              </li>
            )
          })}
        </ol>
      </div>
    </Section>
  )
}
