import { motion, type MotionValue } from 'motion/react'
import { storyContent, type Stop } from '@/content/landing'
import { cn } from '@/lib/cn'
import { STORY_CARDS } from './cards'
import { useStopReveal } from './useStopReveal'

type LayerProps = { stop: Stop; index: number; progress: MotionValue<number>; active: boolean }

function CopyLayer({ stop, index, progress, active }: LayerProps) {
  const eyebrow = useStopReveal(progress, index, 0.6)
  const headline = useStopReveal(progress, index, 1)
  const body = useStopReveal(progress, index, 1.5)
  const t = storyContent
  const count = t.stops.length

  return (
    <div
      className={cn(
        '[grid-area:1/1] self-end lg:self-center',
        active ? 'pointer-events-auto' : 'pointer-events-none',
      )}
      inert={!active}
      aria-hidden={!active}
      data-label-avoid="text"
    >
      <motion.p
        style={eyebrow}
        className="mb-3 flex items-center gap-3 font-mono text-[12px] text-mute lg:mb-6"
      >
        <span className="text-accent-ink">{String(index + 1).padStart(2, '0')}</span>
        <span className="min-w-0 text-ink-2">{stop.label}</span>
        <span className="relative h-px w-16 shrink-0 bg-line-strong">
          <span
            className="absolute inset-y-0 left-0 bg-volta"
            style={{ width: `${((index + 1) / count) * 100}%` }}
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
      data-label-avoid
    >
      <Card active={active} />
    </motion.div>
  )
}

type StoryLayersProps = { progress: MotionValue<number>; activeStop: number }

/** Every stop after the hero, with its position in the full story. */
function useStoryStops() {
  const { stops } = storyContent
  return stops.map((stop, index) => ({ stop, index })).slice(1)
}

export function StoryCopyLayers({ progress, activeStop }: StoryLayersProps) {
  const storyStops = useStoryStops()
  return (
    <div className="grid" aria-live="polite">
      {storyStops.map(({ stop, index }) => (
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
  const storyStops = useStoryStops()
  return (
    <div className="grid">
      {storyStops
        .filter(({ stop }) => !SCENE_ONLY.has(stop.id))
        .map(({ stop, index }) => (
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
