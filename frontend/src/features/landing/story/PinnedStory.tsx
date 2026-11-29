import { motion, useInView, useTransform } from 'motion/react'
import { lazy, Suspense, useRef } from 'react'
import { useAppSelector } from '@/app/hooks'
import { storyContent } from '@/content/landing'
import { selectActiveStop } from '@/features/story/storySlice'
import { useIsDesktop, usePrefersReducedMotion } from '@/hooks/useMediaQuery'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { useResolvedTheme } from '@/hooks/useTheme'
import { ChapterRail } from './ChapterRail'
import { HeroCopy } from './HeroCopy'
import { ScenePoster } from './ScenePoster'
import { StoryCardLayers, StoryCopyLayers } from './StoryLayers'
import { useStoryProgress } from './useStoryProgress'
import { useStorySnap } from './useStorySnap'

const SceneCanvas = lazy(() => import('../scene/SceneCanvas'))

export function PinnedStory() {
  const section = useRef<HTMLElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  const { progress, goToStop } = useStoryProgress(section)
  useStorySnap(section)
  const activeStop = useAppSelector(selectActiveStop)
  const theme = useResolvedTheme()
  const desktop = useIsDesktop()
  const reducedMotion = usePrefersReducedMotion()
  const inView = useInView(section)
  const railOpacity = useTransform(progress, [0, 0.04], [0, 1])
  const sceneHeight = useTransform(progress, [0, 0.06], ['46svh', '34svh'])
  const t = storyContent

  return (
    <section
      ref={section}
      id="how-it-works"
      aria-label={t.sectionLabel}
      className="relative"
      style={{ height: `${t.stops.length * (desktop ? 100 : 90)}svh` }}
    >
      <div ref={frame} className="sticky top-0 h-svh overflow-hidden">
        <motion.div
          className="absolute inset-x-0 top-16 lg:inset-0"
          style={desktop ? undefined : { height: sceneHeight }}
        >
          <ErrorBoundary fallback={<ScenePoster />}>
            <Suspense fallback={<ScenePoster />}>
              <SceneCanvas
                progress={progress}
                theme={theme}
                active={inView}
                lowPower={!desktop}
                zoomScale={desktop ? 1 : 1.45}
                allowShift={desktop}
                still={reducedMotion}
                eventSource={frame}
              />
            </Suspense>
          </ErrorBoundary>
        </motion.div>

        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 bottom-0 h-[62%] bg-[linear-gradient(0deg,var(--t-bg)_0%,color-mix(in_srgb,var(--t-bg)_88%,transparent)_55%,transparent_100%)] lg:hidden"
        />
        <div className="pointer-events-none absolute inset-0 mx-auto flex max-w-[1440px] flex-col justify-end gap-4 px-4 pt-16 pb-6 sm:px-8 lg:flex-row lg:items-center lg:justify-between lg:px-12 lg:pb-0">
          <div className="w-full max-w-[560px] lg:w-[42%]">
            <StoryCopyLayers progress={progress} activeStop={activeStop} />
          </div>
          <div className="w-full max-w-[400px] max-lg:[zoom:0.86] lg:mr-14 lg:mb-auto lg:mt-[17svh] lg:w-[340px] xl:w-[360px]">
            <StoryCardLayers progress={progress} activeStop={activeStop} />
          </div>
        </div>

        <motion.div
          style={{ opacity: railOpacity }}
          className="absolute top-1/2 right-4 hidden -translate-y-1/2 lg:block xl:right-6"
        >
          <ChapterRail active={activeStop} onSelect={goToStop} />
        </motion.div>
      </div>

      <HeroCopy progress={progress} onNext={() => goToStop(1)} />
    </section>
  )
}
