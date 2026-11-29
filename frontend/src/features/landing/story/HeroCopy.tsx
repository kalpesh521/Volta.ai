import { motion, type MotionValue } from 'motion/react'
import { Button, ButtonLink } from '@/components/ui/Button'
import { ArrowRightIcon, ChevronDownIcon, PlayIcon } from '@/components/ui/icons'
import { Pill } from '@/components/ui/Pill'
import { storyContent } from '@/content/landing'
import { DURATION, EASE_OUT_EXPO } from '@/lib/motion'
import { useHeroExit } from './useStopReveal'

const intro = (delay: number) => ({
  initial: { opacity: 0, y: 24 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: DURATION.cinematic, ease: EASE_OUT_EXPO, delay },
})

type HeroCopyProps = { progress: MotionValue<number>; onNext: () => void }

export function HeroCopy({ progress, onNext }: HeroCopyProps) {
  const t = storyContent
  const hero = t.stops[0]!
  const { opacity, scale } = useHeroExit(progress)

  return (
    <div className="pointer-events-none absolute inset-x-0 top-0 z-10 h-svh">
      <motion.div
        style={{ opacity, scale }}
        className="mx-auto flex h-full max-w-[1440px] origin-left flex-col justify-end px-4 pt-16 pb-8 sm:px-8 lg:justify-center lg:px-12 lg:pb-0"
      >
        <div className="pointer-events-auto max-w-[600px] lg:w-[46%]">
          <motion.div {...intro(0.1)} className="mb-5 lg:mb-7">
            <Pill tone="solar">{t.heroPill}</Pill>
          </motion.div>
          <motion.h1
            {...intro(0.2)}
            className="font-display text-[42px] leading-[1.02] font-semibold tracking-[-0.03em] text-balance text-ink sm:text-[60px] lg:text-[84px]"
          >
            {hero.headline}
          </motion.h1>
          <motion.p
            {...intro(0.35)}
            className="mt-4 max-w-[460px] text-[15px] leading-relaxed text-ink-2 lg:mt-6 lg:text-[17px]"
          >
            {hero.body}
          </motion.p>
          <motion.div {...intro(0.5)} className="mt-6 flex flex-wrap gap-3 lg:mt-9">
            <ButtonLink href="/register" size="lg" icon={<ArrowRightIcon size={16} />}>
              {t.getStarted}
            </ButtonLink>
            <Button variant="secondary" size="lg" icon={<PlayIcon size={14} />} onClick={onNext}>
              {t.watchHowItWorks}
            </Button>
          </motion.div>
          <motion.button
            type="button"
            {...intro(0.8)}
            onClick={onNext}
            className="mt-8 flex items-center gap-2 text-left text-[12px] text-mute hover:text-ink lg:mt-12"
          >
            <ChevronDownIcon size={14} className="shrink-0 animate-bounce" />
            {t.scrollCue}
          </motion.button>
        </div>
      </motion.div>
    </div>
  )
}
