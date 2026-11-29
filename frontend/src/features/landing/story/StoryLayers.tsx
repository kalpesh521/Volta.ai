import { motion, type MotionValue } from 'motion/react'
import { ButtonLink } from '@/components/ui/Button'
import { ArrowRightIcon } from '@/components/ui/icons'
import { STOPS, type Stop } from '@/content/landing'
import { cn } from '@/lib/cn'
import { STORY_CARDS } from './cards'
import { useStopReveal } from './useStopReveal'

type LayerProps = { stop: Stop; index: number; progress: MotionValue<number>; active: boolean }

const STORY_STOPS = STOPS.map((stop, index) => ({ stop, index })).slice(1)

function CopyLayer({ stop, index, progress, active }: LayerProps) {
  const eyebrow = useStopReveal(progress, index, 0.6)
  const headline = useStopReveal(progress, index, 1)
  const body = useStopReveal(progress, index, 1.5)
  const finale = index === STOPS.length - 1

  return (
    <div
      className={cn(
        '[grid-area:1/1] self-end lg:self-center',
        active ? 'pointer-events-auto' : 'pointer-events-none',
      )}
      inert={!active}
      aria-hidden={!active}
    >
      <motion.p
        style={eyebrow}
        className="mb-3 flex items-center gap-3 font-mono text-[12px] text-mute lg:mb-6"
      >
        <span className="text-accent-ink">{String(index + 1).padStart(2, '0')}</span>
        <span className="text-ink-2">{stop.label}</span>
        <span className="relative h-px w-16 bg-line-strong">
          <span
            className="absolute inset-y-0 left-0 bg-volta"
            style={{ width: `${((index + 1) / STOPS.length) * 100}%` }}
          />
        </span>
      </motion.p>
      <motion.h2
        style={headline}
        className="font-display text-[30px] leading-[1.05] font-semibold tracking-[-0.03em] text-balance text-ink sm:text-[44px] lg:text-[58px]"
      >
        {stop.headline}
      </motion.h2>
      <motion.p
        style={body}
        className="mt-3 max-w-[400px] text-[14px] leading-relaxed text-ink-2 sm:text-[15px] lg:mt-6 lg:text-[16px]"
      >
        {stop.body}
      </motion.p>
      {finale && (
        <motion.div
          style={body}
          className="mt-4 flex gap-2 sm:gap-3 lg:mt-8 [&>a]:max-sm:h-11 [&>a]:max-sm:px-4 [&>a]:max-sm:text-[13px]"
        >
          <ButtonLink href="/register" size="lg" icon={<ArrowRightIcon size={16} />}>
            Create free account
          </ButtonLink>
          <ButtonLink href="#contact" variant="secondary" size="lg">
            Talk to us
          </ButtonLink>
        </motion.div>
      )}
    </div>
  )
}

const SCENE_ONLY = new Set<Stop['id']>(['channels'])

function CardLayer({ stop, index, progress, active }: LayerProps) {
  const { opacity, y } = useStopReveal(progress, index, 1.2)
  const Card = STORY_CARDS[stop.id]
  return (
    <motion.div
      style={{ opacity, y }}
      className={cn(
        '[grid-area:1/1] self-end lg:self-start',
        active ? 'pointer-events-auto' : 'pointer-events-none',
      )}
      inert={!active}
      aria-hidden={!active}
    >
      <Card />
    </motion.div>
  )
}

type StoryLayersProps = { progress: MotionValue<number>; activeStop: number }

export function StoryCopyLayers({ progress, activeStop }: StoryLayersProps) {
  return (
    <div className="grid" aria-live="polite">
      {STORY_STOPS.map(({ stop, index }) => (
        <CopyLayer
          key={stop.id}
          stop={stop}
          index={index}
          progress={progress}
          active={activeStop === index}
        />
      ))}
    </div>
  )
}

export function StoryCardLayers({ progress, activeStop }: StoryLayersProps) {
  return (
    <div className="grid">
      {STORY_STOPS.filter(({ stop }) => !SCENE_ONLY.has(stop.id)).map(({ stop, index }) => (
        <CardLayer
          key={stop.id}
          stop={stop}
          index={index}
          progress={progress}
          active={activeStop === index}
        />
      ))}
    </div>
  )
}
