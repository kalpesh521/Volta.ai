import { useMotionValue, useMotionValueEvent } from 'motion/react'
import { useCallback, useEffect, useRef, type RefObject } from 'react'
import { useAppDispatch } from '@/app/hooks'
import { activeStopChanged } from '@/features/story/storySlice'
import { clamp } from '@/lib/motion'
import { scrollToTarget } from '@/lib/scroller'
import { STOP_COUNT, stopFromProgress } from '../scene/sceneTimeline'

export function useStoryProgress(target: RefObject<HTMLElement | null>) {
  const dispatch = useAppDispatch()
  const lastStop = useRef(-1)
  const progress = useMotionValue(0)

  useEffect(() => {
    let frame = 0
    const measure = () => {
      frame = 0
      const el = target.current
      if (!el) return
      const travel = el.offsetHeight - window.innerHeight
      progress.set(travel > 0 ? clamp(-el.getBoundingClientRect().top / travel) : 0)
    }
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(measure)
    }
    measure()
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
    }
  }, [progress, target])

  const sync = useCallback(
    (value: number) => {
      const stop = stopFromProgress(value)
      if (stop === lastStop.current) return
      lastStop.current = stop
      dispatch(activeStopChanged(stop))
    },
    [dispatch],
  )

  useMotionValueEvent(progress, 'change', sync)
  useEffect(() => {
    sync(progress.get())
  }, [progress, sync])

  const goToStop = (index: number) => {
    const el = target.current
    if (!el) return
    const top = el.getBoundingClientRect().top + window.scrollY
    const travel = el.offsetHeight - window.innerHeight
    scrollToTarget(top + (travel * index) / (STOP_COUNT - 1))
  }

  return { progress, goToStop }
}
